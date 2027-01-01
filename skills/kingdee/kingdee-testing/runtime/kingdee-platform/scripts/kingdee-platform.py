#!/usr/bin/env python3
"""苍穹平台操作与回读。按项目配置选择目标环境。"""
import argparse
from dataclasses import replace
import json
from pathlib import Path
import re
import sys
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError, fromstring
from time import monotonic, sleep

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().with_name("kingdee_dev")))
from database import metadata_state, portal_context
from environment import check_operation, companion, profile, task_space
from bills import bill_context, bill_rows, check_bill_numbers, workbook_keys
from bill_native import invoke_bill_cli
from packages import canonical, file_sha256
from runner import design_matches, invoke, monitor_logs, verify_page
from templates import FORMS, configure_context, template_details, template_matches, template_rows
from resources import (PLATFORM_FORMS, SOURCES, conversion_rule, junit_result, read_resource, schedule_program,
                       workflow_model)
from openapi import check_api_configuration, get_meta_fields
from api_app import add_api_app_command
from api_catalog import add_api_catalog_command
from integration import GROUPS, add_integration_management_commands, list_integration_menu
from fixtures import add_fixture_command
from serviceflows import add_service_flow_command
from junitcase import add_junit_case_command
from valuerules import add_value_rule_command
from dataintegration import add_data_integration_command
from webapi import add_webapi_command
from custom_api import add_custom_api_command
from mservice_api import add_mservice_api_command
from external_api import add_external_api_command
from flow_api import add_flow_api_command
from metadata_export import export_metadata, read_for_inspection
from metadata_import import invoke_cli
from numbering import add_numbering_command
from portal_ops import add_portal_commands
from portal_menus import add_menu_command
from portal_scripts import add_script_command
from records import add_records_command
from reconcile import add_reconcile_command
from storage_cleanup import add_storage_cleanup_command


def emit(data):
    print(json.dumps(data, ensure_ascii=False), flush=True)


def check_schedule_program(args):
    program = schedule_program(args.plan)
    invoke("schedule-program", args.timeout, context={
        "id": str(program["program_id"]), "code": program["program_code"],
    })
    emit({"step": "schedule-program-readback", **program})
    return 0


def review_formula_packages(packages, registry=None, templates=(), review_layout=False, runtime_entities=()):
    # Single-capability installs include the metadata guard as a platform dependency.
    from importlib.util import module_from_spec, spec_from_file_location
    guard = companion("kingdee-metadata-change") / "scripts/metadata_package_guard.py"
    if not guard.is_file():
        raise ValueError("未找到元数据预检入口，请安装同版本的元数据变更工具")
    spec = spec_from_file_location("metadata_package_guard", guard)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.path.insert(0, str(guard.parent))
    try:
        result, code = module.review_formulas(packages, registry, templates, review_layout, runtime_entities)
    finally:
        sys.path.pop(0)
    emit({"step": "metadata-formula-review", **result})
    return code, result["blocked"]


def reviewed_candidate(path, env, digest):
    """Match a trusted local release check to one proposed ZIP before opening a portal session."""
    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("预检报告含重复字段")
        return fields

    report = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_fields)
    try:
        check = report["checks"]["bindings"]
        if (report["workflow"] != "release" or check["kind"] != "bindings" or check["environment"] != env
                or report["result"] != "PASS" or check["result"] != "PASS" or report["issues"] != []
                or any(check[k] != [] for k in ("issues", "blocked", "excluded_from_proposal"))):
            raise ValueError("挂载预检未通过或与目标环境不符")

        commits, prefix, refs = check["commits"], check["prefix"], check["references"]
        if not (isinstance(commits, list) and commits and all(
                re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", c) for c in commits)):
            raise ValueError("挂载预检缺少有效目标提交")
        if not (isinstance(prefix, str) and prefix.endswith(".") and isinstance(refs, list) and refs):
            raise ValueError("挂载预检未命中项目类")
        for ref in refs:
            if (not isinstance(ref, list) or len(ref) != 3 or not isinstance(ref[1], str)
                    or not ref[1].startswith(prefix) or ref[2] not in ("added", "existing")):
                raise ValueError("挂载预检中的项目类记录无效")

        proposed = check["proposed_sha256"]
        if not isinstance(proposed, dict) or sorted(proposed) != check["remaining_for_review"]:
            raise ValueError("挂载预检与拟导入清单不符")
        if not all(name and re.fullmatch("[0-9a-f]{64}", value) for name, value in proposed.items()):
            raise ValueError("挂载预检中的 ZIP 摘要无效")
        matches = [name for name, value in proposed.items() if value == digest]
        if len(matches) != 1:
            raise ValueError("挂载预检未唯一匹配本次 ZIP 摘要")
        return matches[0]
    except (KeyError, TypeError) as exc:
        raise ValueError("挂载预检报告缺少必要字段或格式不符") from exc


def metadata(args):
    if args.mode == "review-formulas":
        return review_formula_packages(args.packages, args.function_registry, args.template, args.review_layout,
                                       getattr(args, "runtime_entity", ()))[0]
    report = getattr(args, "release_report", None)
    if args.mode == "import" or report:
        package = args.zip.resolve()
        digest_before = file_sha256(package)
        if report:
            reviewed = reviewed_candidate(report, args.env, digest_before)
    if args.mode == "import":
        if review_formula_packages([package], getattr(args, "function_registry", None))[1]:
            raise ValueError("包或函数注册依据待核，未发起导入。请核对目标版本并重新审查")

    space = getattr(args, "task_space", None)
    if args.mode != "inspect":
        transport = getattr(args, "transport", None)
        if transport == "cli" and space is not None:
            raise ValueError("--transport cli 不使用浏览器，请去掉 --task-space 或省略 --transport")
        if transport != "cli":
            space = task_space(space)
            args.task_space = space
            args.transport = transport or ("browser" if space is not None else "cli")
    if args.mode == "export":
        return export_metadata(args)
    package = args.zip.resolve()
    (app_id, unit_id), pages, digest = read_for_inspection(package)
    if (args.mode == "import" or report) and digest != digest_before:
        raise ValueError("元数据包在预检期间发生变化，未发起导入")
    if report and [page.code for page in pages] != [reviewed]:
        raise ValueError("挂载预检对象与 ZIP 内页面不符")
    context = portal_context(app_id, unit_id)
    design_present = {}
    matches = {}
    checked_pages = []
    compare_design = getattr(args, "compare_design", False)
    read_options = {"design_only": True} if compare_design else {}
    for page in pages:
        current = metadata_state(page.code, page.entity["number"], **read_options)
        design_present[page.code] = bool(current["form"])
        if compare_design:
            matches[page.code] = {
                "form": design_matches(page.design, current["form"]),
                "entity": None if page.shared else design_matches(page.entity, current["entity"]),
            }
        if args.mode == "import" and page.shared:
            entity = current["entity"]
            if (len(current["form"]) != 1 or current["form"][0]["fid"] != page.design["id"] or
                    len(entity) != 1 or entity[0]["fid"] != page.entity["id"]):
                raise ValueError("目标环境的布局或共享实体在预检后发生变化")
            page = replace(page, entity={**page.entity, "version": str(entity[0]["fversion"]),
                                         "xml": canonical(fromstring(entity[0]["fdata"]))})
        checked_pages.append(page)
    emit({
        "step": "package-verified", "sha256": digest, "app": context["app_code"],
        "unit": context["unit_name"], "pages": [page.code for page in pages],
        "design_present": design_present,
        **({"design_matches": matches} if matches else {}),
    })
    if args.mode == "inspect":
        return int(any(False in fields.values() for fields in matches.values()))
    if args.transport == "cli":
        events = invoke_cli(args.mode, args.timeout, context=context, path=package, sha256_digest=digest,
                            expected_files=len(pages), emit=emit)
    elif args.mode == "session":
        events = invoke("metadata-session", args.timeout, context=context, taskSpaceId=space)
    else:
        events = invoke("metadata-import", args.timeout, context=context, path=str(package), sha256=digest,
                        expectedFiles=len(pages), taskSpaceId=space)
    if args.mode == "session":
        return 0
    # A previous import may already match this ZIP. Readback alone cannot prove this attempt completed.
    summaries = [event for event in events if event.get("step") == "import-completed"]
    if len(summaries) != 1 or summaries[0].get("files") != len(pages) or summaries[0].get("failed") != 0:
        raise ValueError("未确认本次元数据导入的成功与失败文件数，请核对平台导入记录后再决定是否重传")
    return verify_metadata_pages(checked_pages, args.verify_timeout)


def verify_metadata_pages(pages, timeout):
    results = [verify_page(page, timeout) for page in pages]
    passed = bool(results) and all(page.get("status") == "needs_runtime_check" for page in results)
    status = "needs_runtime_check" if passed else "readback_mismatch"
    emit({"step": "database-verification", "passed": passed, "status": status, "pages": results})
    return 0 if passed else 1


def bill_transport(args, context, *, output=None, path=None, digest=None, guard=None):
    space = getattr(args, "task_space", None)
    transport = getattr(args, "transport", None)
    if transport == "cli" and space is not None:
        raise ValueError("--transport cli 不使用浏览器，请去掉 --task-space 或省略 --transport")
    if transport == "browser" or space is not None:
        space = task_space(space)
        if guard is not None:
            guard()
        return invoke(f"bill-{args.mode}", args.timeout, context=context, output=output,
                      path=str(path) if path is not None else None, sha256=digest, taskSpaceId=space)
    return invoke_bill_cli(args.mode, args.timeout, context=context, output=output, path=path,
                           digest=digest, emit=emit, guard=guard)


def bill(args):
    if args.mode == "import" and (args.data_row <= args.header_row or args.header_row < 1):
        raise ValueError("数据起始行必须位于技术表头下方")
    context = bill_context(args.form)
    if args.mode == "check":
        rows = bill_rows(context, args.number)
        evidence, passed = check_bill_numbers(args.form, args.number, rows, args.expect)
        emit(evidence)
        return 0 if passed else 1
    if args.mode == "session":
        bill_transport(args, context)
        return 0
    if args.mode == "preview":
        rows = bill_rows(context, [args.number])
        if len(rows) != 1:
            raise ValueError("按编码在 所选环境中查不到唯一的打印单据")
        context.update(id=str(rows[0]["fid"]), number=args.number)
        if args.template:
            definition = template_details("print", args.template)
            if definition["fbillformid"] != args.form or definition["fenable"] != "1" or not definition["fprinttplid"]:
                raise ValueError("打印模板必须已启用并属于指定单据")
            context["printTemplate"] = {"code": args.template, "id": definition["fprinttplid"]}
        bill_transport(args, context, output=download_path(args.output, ".pdf"))
        return 0
    if args.mode == "export":
        rows = bill_rows(context, [args.number])
        if len(rows) != 1:
            raise ValueError("按编码在 所选环境中查不到唯一的导出单据")
        templates = [row for row in template_rows("export", form=args.form, limit=50) if row["fenable"] == "1"]
        if len(templates) != 1 or templates[0]["fnumber"] != args.template:
            raise ValueError("平台须能唯一选择指定的启用导出模板")
        filters = profile().get("billExportFilters", {}).get(args.form, [])
        context.update(id=str(rows[0]["fid"]), number=args.number, filters=filters)
        bill_transport(args, context, output=download_path(args.output))
        return 0
    expected, digest, columns = workbook_keys(
        args.xlsx, args.form, context["numberField"], args.header_row, args.data_row)
    if args.expect_count is not None and len(expected) != args.expect_count:
        raise ValueError("工作簿业务编码数与 --expect-count 不一致，导入已停止")
    if args.expect_sha256 is not None and digest != args.expect_sha256.lower():
        raise ValueError("工作簿摘要与 --expect-sha256 不一致，导入已停止")
    if args.template:
        definition = template_details("import", args.template)
        fields = {row["ffieldkey"] for row in definition["fields"] if row["fisimport"] == "1"}
        if definition["fbizobject"] != args.form or definition["fenable"] != "1" or any(
                column not in fields and column.split(".", 1)[0] not in fields for column in columns):
            raise ValueError("工作簿技术列与指定的可用导入模板不匹配")
    context["importMode"] = args.import_mode
    context["keyField"] = args.key_field or context["numberField"]
    if context["keyField"] != context["numberField"]:
        raise ValueError("当前回读校验支持按目标单据的实际编码字段匹配")
    existing = bill_rows(context, expected)
    existing_codes = [row["fnumber"] for row in existing]
    if len(set(existing_codes)) != len(existing_codes):
        raise ValueError("候选编码在目标单据中存在重复，导入已停止")
    if args.import_mode == "new" and existing:
        raise ValueError("新增批次包含已存在的编码")
    if args.import_mode == "override" and set(existing_codes) != set(expected):
        raise ValueError("更新批次包含 所选环境中不存在的编码")
    original_ids = {row["fnumber"]: row["fid"] for row in existing}
    emit({"step": "bill-input", "form": args.form, "template": args.template,
          "records": len(expected), "sha256": digest})
    context.update(expectedCount=len(expected), allNew=not existing)

    def guard():
        if bill_rows(context, expected) != existing:
            raise ValueError("候选编码在预检后发生变化，导入已停止")

    bill_transport(args, context, path=args.xlsx.resolve(), digest=digest, guard=guard)
    deadline = monotonic() + args.verify_timeout
    while True:
        rows = bill_rows(context, expected)
        verified = len(rows) == len(expected) and {row["fnumber"] for row in rows} == set(expected) and all(
            row["fnumber"] in expected and (
                expected[row["fnumber"]] is None or "fname" not in row
                or row["fname"] == expected[row["fnumber"]]
            ) and original_ids.get(row["fnumber"], row["fid"]) == row["fid"] for row in rows
        )
        if verified or monotonic() >= deadline:
            break
        sleep(min(1, max(0, deadline - monotonic())))
    emit({"step": "bill-readback", "database": context["database"], "passed": verified, "rows": rows})
    return 0 if verified else 1


def template(args):
    if args.mode == "export-print":
        definition = template_details("print", args.code)
        invoke("template-export-print", args.timeout, context={"code": args.code, "id": str(definition["fid"])},
               output=download_path(args.output, ".zip"))
        return 0
    if args.mode == "copy-print":
        if not re.fullmatch(r"[a-z0-9_]{1,80}", args.code) or not args.name.strip():
            raise ValueError("打印模板编码须使用小写字母、数字或下划线，且名称必填")
        if template_rows("print", args.code, limit=1):
            raise ValueError("平台打印模板目标编码已经存在")
        source = template_details("print", args.source)
        invoke("template-copy-print", args.timeout, context={
            "source": args.source, "sourceId": str(source["fid"]), "code": args.code, "name": args.name,
        })
        actual = template_details("print", args.code)
        verified = (actual["fbillformid"] == source["fbillformid"] and bool(actual["fprinttplid"])
                    and actual["fprinttplid"] != source["fprinttplid"]
                    and actual["fisdefault"] in (None, False, "0", " "))
        emit({"step": "print-template-readback", "passed": verified, "code": args.code,
              "bill": actual["fbillformid"]})
        return 0 if verified else 1
    if args.mode == "configure":
        config = json.loads(args.config.read_text(encoding="utf-8"))
        context = configure_context(config, args.update, args.config.resolve().parent)
        invoke("template-configure", args.timeout, context=context)
        actual = template_details(context["kind"], context["header"]["number"])
        verified = template_matches(context, actual) and (not context["id"] or str(actual["fid"]) == context["id"])
        emit({"step": "template-readback", "passed": verified, "code": actual["fnumber"]})
        if verified:
            invoke("template-load", args.timeout, context={
                "form": context["form"], "id": str(actual["fid"]), "code": actual["fnumber"],
            })
        return 0 if verified else 1
    if args.mode == "list":
        emit({"kind": args.kind, "rows": template_rows(args.kind, args.code, args.form, args.limit)})
        return 0
    definition = template_details(args.kind, args.code)
    if args.mode == "show":
        emit(definition)
        return 0
    output = download_path(args.output)
    invoke("template-download", args.timeout,
           context={"form": FORMS[args.kind], "id": str(definition["fid"]), "code": args.code},
           output=output)
    return 0


def download_path(path, suffix=".xlsx"):
    output = path.resolve() if path else None
    if output and (path.is_symlink() or output.suffix.lower() != suffix or output.exists() or not output.parent.is_dir()):
        raise ValueError(f"--output 须指向已有目录下尚未存在的 {suffix} 文件")
    return str(output) if output else None


def resource(args):
    filters = {}
    for pair in args.where:
        key, separator, value = pair.partition("=")
        if not separator or not key or not value or key in filters:
            raise ValueError("--where 应为不重复的 字段=值")
        filters[key] = value
    rows = read_resource(args.resource, filters, args.limit)
    emit({"resource": args.resource, "rows": rows})
    if args.check_platform:
        form, list_view = PLATFORM_FORMS[args.resource]
        invoke("form-check", args.timeout, context={"form": form, "list": list_view})
    return 0 if rows else 1


def query_template(args):
    if not re.fullmatch(r"[\w.-]{1,100}", args.code):
        raise ValueError("模板编码含有不支持的字符")
    template_details(args.kind, args.code)
    invoke("query-template", args.timeout, context={"code": args.code})
    return 0


def junit(args):
    cases = read_resource("junit", {"fnumber": args.code, "ftype": "1"}, 2)
    if len(cases) != 1:
        raise ValueError("当前 所选环境中没有唯一匹配的 JUnit 用例")
    case = cases[0]
    before = junit_result(case["fid"])
    invoke("junit-run", args.timeout, context={"code": args.code, "object": case["fobject"]})
    deadline = monotonic() + args.verify_timeout
    while True:
        result = junit_result(case["fid"])
        if result and (before is None or result["fid"] != before["fid"]):
            resolution = (result["freturnmsg"] or "").strip()
            passed = result["fresulttype"] == "0" and resolution == "执行成功" and int(result["ftestnumber"] or 0) > 0
            emit({"step": "junit-readback", "passed": passed, "cases": result["ftestnumber"],
                  "code": args.code, "time": result["fdatetime"].isoformat(),
                  "status": resolution if resolution in {"执行成功", "执行失败"} else "待核验"})
            return 0 if passed else 1
        if monotonic() >= deadline:
            raise ValueError("没有回读到本次执行的新 JUnit 结果")
        sleep(min(1, max(0, deadline - monotonic())))


def api_metadata(args):
    if not re.fullmatch(r"[a-zA-Z0-9_]{1,100}", args.form):
        raise ValueError("无效的表单标识")
    emit({"step": "openapi-metadata-verified", **get_meta_fields(args.form)})
    return 0


def schedule_detect(args):
    plans = read_resource("schedule-plan", {"fnumber": args.code}, 2)
    if len(plans) != 1:
        raise ValueError("平台调度计划编码没有唯一匹配")
    plan = plans[0]
    jobs = read_resource("schedule-job", {"fid": plan["fjobid"]}, 2)
    if len(jobs) != 1:
        raise ValueError("平台调度计划未找到唯一的对应作业")
    conditions = {"fjobid": plan["fjobid"], "fscheduleid": plan["fid"]}
    old = {row["fid"] for row in read_resource("schedule-run", conditions, 10)}
    events = invoke("schedule-detect", args.timeout, context={"code": args.code, "id": str(plan["fid"])})
    traces = {trace.lower() for event in events for trace in event.get("traceIds", []) if trace}
    deadline = monotonic() + args.verify_timeout
    reported = set()
    while True:
        new = [row for row in read_resource("schedule-run", conditions, 10) if row["fid"] not in old]
        for row in new:
            state = (row["fid"], row["fstatus"])
            if state not in reported:
                emit({"step": "schedule-run-readback", "code": args.code, "run": row["fid"],
                      "status": row["fstatus"], "traceId": row["ftraceid"]})
                reported.add(state)
        if len(new) > 1:
            matched = [row for row in new if str(row["ftraceid"] or "").lower() in traces]
            if len(matched) != 1:
                raise ValueError("同计划和作业出现多条新运行，无法唯一关联本次检测。请按已输出的运行内码和 TraceId 核查")
            new = matched
        if new and new[0]["fstatus"] == "COMPLETED":
            return 0
        if new and new[0]["fstatus"] in {"FAILED", "ERROR", "CANCELED", "CANCELLED", "TIMEOUT"}:
            return 1
        if monotonic() >= deadline:
            raise ValueError("未回读到已完成的调度作业，请先检查本次运行记录再重试")
        sleep(min(3, max(0, deadline - monotonic())))


def workflow_check(args):
    model = workflow_model(args.code)
    invoke("workflow-check", args.timeout, context={
        "id": str(model["fid"]), "code": model["fnumber"], "bill": model["fentrabill"],
    })
    emit({"step": "workflow-definition-readback", **model})
    return 0


def conversion_check(args):
    rule = conversion_rule(args.rule_id)
    pairs = set(rule.pop("field_pairs"))
    expected = [pair.partition("=") for pair in args.mapping]
    if any(not source or not separator or not target for source, separator, target in expected):
        raise ValueError("字段映射的格式为 源字段=目标字段")
    verified = all((source, target) in pairs for source, _, target in expected)
    invoke("form-check", args.timeout, context={"form": "botp_crlist", "list": False})
    emit({"step": "conversion-rule-readback", "mapping_verified": verified, **rule})
    return 0 if verified else 1


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", choices=("dev", "prod"), default="dev", help="选择当前工程环境，默认 dev，生产须显式指定 prod")
    parser.add_argument("--export-snapshot", help="明确已核实的版本、组织及数据范围，保存导出时返回本地复用回执")
    parser.add_argument("--export-log", type=Path, help="同任务共用的私有 SQLite 清单，配合 --export-snapshot 自动核对并返回首份原件")
    parser.add_argument("--reuse-export", help="按本次快照和原回执核对已有输出，不调用平台或重导")
    commands = parser.add_subparsers(dest="command", required=True)
    meta = commands.add_parser("metadata", help="检查、原生导出或导入普通页面元数据 ZIP 并回读")
    metadata_modes = meta.add_subparsers(dest="mode", required=True)
    formulas = metadata_modes.add_parser("review-formulas", help="离线批量审查原生表达式、字段和编号")
    formulas.add_argument("packages", nargs="+", type=Path)
    formulas.add_argument("--function-registry", type=Path, help="目标版本同一引擎的函数注册依据 JSON")
    formulas.add_argument("--runtime-entity", type=Path, action="append", default=[], help="同版运行实体 JSON，可重复")
    formulas.add_argument("--review-layout", action="store_true", help="按模板核对四端视图的分区、列、筛选和汇总")
    formulas.add_argument("--template", action="append", type=Path, default=[], help="同版原生模板 ZIP，可重复")
    formulas.set_defaults(timeout=120, verify_timeout=0)
    for mode in ("inspect", "session", "import", "export"):
        command = metadata_modes.add_parser(mode)
        command.add_argument("--timeout", type=int, default=120)
        if mode == "export":
            command.set_defaults(verify_timeout=0)
            command.add_argument("form", help="页面编码")
            delivery = command.add_mutually_exclusive_group(required=True)
            delivery.add_argument("--output", type=Path)
            delivery.add_argument("--discard", action="store_true", help="验证后不保留 ZIP")
        else:
            command.add_argument("--verify-timeout", type=int, default=20)
            command.add_argument("zip", type=Path)
        if mode == "inspect":
            command.add_argument("--compare-design", action="store_true", help="比对包内表单和实体的设计 ID、版本、XML，差异返回 1")
        if mode in ("inspect", "import"):
            command.add_argument("--release-report", type=Path, help="按 release 预检报告核对目标环境、对象和 ZIP 摘要")
        if mode == "import":
            command.add_argument("--function-registry", type=Path, help="目标版本同一引擎的函数注册依据 JSON")
        if mode != "inspect":
            command.add_argument("--transport", choices=("cli", "browser"),
                                 help="默认纯 CLI，提供任务空间时自动复用该浏览器会话。显式 cli 只用本地会话")
            command.add_argument("--task-space", type=int, help="在当前代理控制的 ego-browser 任务空间另开临时页")
    bills = commands.add_parser("bill", help="使用业务单据原生模板导入并校验")
    operations = bills.add_subparsers(dest="mode", required=True)
    for mode in ("check", "session", "import", "export", "preview"):
        operation = operations.add_parser(mode)
        operation.add_argument("form")
        operation.add_argument("--timeout", type=int, default=120)
        operation.add_argument("--verify-timeout", type=int, default=20)
        if mode != "check":
            operation.add_argument("--transport", choices=("cli", "browser"),
                                   help="默认使用原生 CLI 会话。指定 browser 时复用所选环境的浏览器")
            operation.add_argument("--task-space", type=int, help="显式复用此浏览器任务空间")
        if mode == "check":
            operation.add_argument("number", nargs="+")
            operation.add_argument("--expect", choices=("present", "absent"),
                                   help="按每个编码断言恰好一条或零条，只输出计数和断言结果")
        if mode == "export":
            operation.add_argument("number")
            operation.add_argument("--template", required=True)
            operation.add_argument("--output", type=Path)
        if mode == "preview":
            operation.add_argument("number")
            operation.add_argument("--template", help="使用指定的启用打印模板编码")
            operation.add_argument("--output", type=Path)
        if mode == "import":
            operation.add_argument("xlsx", type=Path)
            operation.add_argument("--expect-count", type=int, help="预期的工作簿业务编码数")
            operation.add_argument("--expect-sha256", help="预期的工作簿 SHA256")
            operation.add_argument("--import-mode", choices=("new", "override", "overridenew"), default="new")
            operation.add_argument("--key-field", choices=("number", "billno"))
            operation.add_argument("--template", help="回读并校验工作簿所用的自定义模板编码")
            operation.add_argument("--header-row", type=int, default=3)
            operation.add_argument("--data-row", type=int, default=5)
    templates = commands.add_parser("template", help="查询模板、配置模板或直接下载")
    choices = templates.add_subparsers(dest="mode", required=True)
    for mode in ("list", "show", "configure", "download", "copy-print", "export-print"):
        operation = choices.add_parser(mode)
        operation.add_argument("--timeout", type=int, default=120)
        operation.set_defaults(verify_timeout=0)
        if mode == "configure":
            operation.add_argument("config", type=Path)
            operation.add_argument("--update", action="store_true")
            continue
        if mode == "copy-print":
            operation.add_argument("source")
            operation.add_argument("code")
            operation.add_argument("name")
            continue
        if mode == "export-print":
            operation.add_argument("code")
            operation.add_argument("--output", type=Path)
            continue
        operation.add_argument("kind", choices=("import",) if mode == "download" else tuple(FORMS))
        if mode == "list":
            operation.add_argument("--code")
            operation.add_argument("--form")
            operation.add_argument("--limit", type=int, choices=range(1, 51), default=10)
        else:
            operation.add_argument("code")
        if mode == "download":
            operation.add_argument("--output", type=Path)
    lookup = commands.add_parser("resource", help="读取当前环境的对象和运行记录")
    lookup.add_argument("resource", choices=tuple(SOURCES))
    lookup.add_argument("--where", action="append", default=[], metavar="FIELD=VALUE")
    lookup.add_argument("--limit", type=int, choices=range(1, 51), default=5)
    lookup.add_argument("--check-platform", action="store_true", help="通过平台接口加载对应功能入口")
    lookup.add_argument("--timeout", type=int, default=30)
    lookup.set_defaults(verify_timeout=0)
    query = commands.add_parser("query-template", help="用原生查询分析器验证所选环境的系统库中的模板")
    query.add_argument("code")
    query.add_argument("--kind", choices=("import", "export"), default="import")
    query.add_argument("--timeout", type=int, default=30)
    query.set_defaults(verify_timeout=0)
    tests = commands.add_parser("junit", help="执行一条所选环境的JUnit 用例并回读运行结果")
    tests.add_argument("code")
    tests.add_argument("--timeout", type=int, default=50)
    tests.add_argument("--verify-timeout", type=int, default=25)
    api = commands.add_parser("api-metadata", help="用已配置的所选环境的OpenAPI 鉴权并读取业务对象字段")
    api.add_argument("form")
    api.set_defaults(timeout=1, verify_timeout=0)
    api_config = commands.add_parser("api-inspect", help="按完整路由核对 OpenAPI 管理配置")
    api_config.add_argument("path")
    api_config.add_argument("--registration", action="store_true", help="分别回读处理方法、自定义分类和分组")
    api_config.add_argument("--expect-handler", help="断言登记的方法名，同时回读分类与分组")
    api_config.add_argument("--expect-custom-sort", help="断言自定义分类编码，不以分组代替")
    api_config.set_defaults(timeout=1, verify_timeout=0, handler=check_api_configuration)
    schedule = commands.add_parser("schedule-detect", help="调用原生调度计划试运行检测")
    schedule.add_argument("code")
    schedule.add_argument("--timeout", type=int, default=100)
    schedule.add_argument("--verify-timeout", type=int, default=150)
    executor = commands.add_parser("schedule-program", help="核对调度计划、作业和注册的调度执行程序")
    executor.add_argument("plan")
    executor.add_argument("--timeout", type=int, default=30)
    executor.set_defaults(verify_timeout=0, handler=check_schedule_program)
    workflow = commands.add_parser("workflow-check", help="加载所选环境的流程模型并回读已发布定义")
    workflow.add_argument("code")
    workflow.add_argument("--timeout", type=int, default=30)
    workflow.set_defaults(verify_timeout=0)
    menu = commands.add_parser("integration-menu", help="列出集成管理七组菜单及其表单标识")
    menu.add_argument("--group", choices=GROUPS)
    menu.set_defaults(verify_timeout=0)
    app_menu = commands.add_parser("platform-menu", help="盘点 OpenAPI 或调度中心的菜单和操作")
    app_menu.add_argument("app", choices=("open", "disp"), help="open 为 OpenAPI，disp 为调度中心")
    app_menu.set_defaults(verify_timeout=0, handler=list_integration_menu)
    for menu_parser, timeout in ((menu, 510), (app_menu, 210)):
        menu_parser.add_argument("--form", help="核对指定功能表单的设计字段和按钮")
        menu_parser.add_argument("--menu-path", help="使用 / 分隔的完整菜单路径，适用于共享同一表单的功能")
        menu_parser.add_argument("--contracts", action="store_true", help="列出每个功能表单的设计字段和按钮")
        menu_parser.add_argument("--check-platform", action="store_true", help="加载指定功能的所选环境的原生入口")
        menu_parser.add_argument("--timeout", type=int, default=timeout)
    add_api_app_command(commands)
    add_api_catalog_command(commands)
    add_fixture_command(commands)
    add_service_flow_command(commands)
    add_junit_case_command(commands)
    add_value_rule_command(commands)
    add_integration_management_commands(commands)
    add_data_integration_command(commands)
    add_webapi_command(commands)
    add_custom_api_command(commands)
    add_mservice_api_command(commands)
    add_external_api_command(commands)
    add_flow_api_command(commands)
    add_portal_commands(commands)
    add_menu_command(commands)
    add_script_command(commands)
    add_records_command(commands)
    add_numbering_command(commands)
    add_reconcile_command(commands)
    add_storage_cleanup_command(commands)
    conversion = commands.add_parser("conversion-check", help="核对所选环境的转换规则和指定字段映射")
    conversion.add_argument("rule_id")
    conversion.add_argument("--mapping", action="append", default=[], metavar="源字段=目标字段")
    conversion.add_argument("--timeout", type=int, default=30)
    conversion.set_defaults(verify_timeout=0)
    monitor = commands.add_parser("logs", help="通过 Monitor 按 TraceId 查询或监听日志", description="通过 Monitor 按 TraceId 查询或监听日志。")
    log_modes = monitor.add_subparsers(dest="mode", required=True)
    for mode in ("query", "watch"):
        operation = log_modes.add_parser(mode)
        operation.add_argument("trace_id")
        operation.add_argument("--scope", required=True, help="本次查询范围")
        operation.add_argument("--approval-ref", required=True, help="当前任务的授权依据")
        operation.add_argument("--level", choices=("INFO", "WARN", "ERROR", "DEBUG"))
        operation.add_argument("--limit", type=int, choices=range(1, 201), default=30)
        operation.set_defaults(timeout=1, verify_timeout=0)
        if mode == "query":
            operation.add_argument("--start", required=True)
            operation.add_argument("--end", required=True)
            operation.add_argument("--brief", action="store_true", help="指定 Trace 的最早观测错误")
            operation.add_argument("--output", type=Path, help="新建脱敏日志 JSONL")
            operation.add_argument("--op-key")
        else:
            operation.add_argument("--duration", type=int, choices=range(1, 601), default=30)
            operation.add_argument("--interval", type=int, choices=range(5, 31), default=5)
    return parser


def tracked_export(log, key, output, transfer, receipt):
    """Commit the reservation before contacting the platform. Never reclaim an uncertain request."""
    import os
    import sqlite3
    from contextlib import closing

    log = log.absolute()
    if log == output or log.is_symlink() or (log.exists() and not log.is_file()):
        raise ValueError("请在本次任务的私有目录单独指定导出清单")
    try:
        fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        pass
    else:
        os.close(fd)
    try:
        with closing(sqlite3.connect(log)) as db:
            with db:
                db.execute("BEGIN IMMEDIATE")
                tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
                if tables and tables != [("kingdee_exports",)]:
                    raise ValueError("指定文件不是本任务的导出清单")
                db.execute("CREATE TABLE IF NOT EXISTS kingdee_exports ("
                           "request TEXT PRIMARY KEY, path TEXT UNIQUE NOT NULL, receipt TEXT)")
                row = db.execute("SELECT path, receipt FROM kingdee_exports WHERE request=?", (key,)).fetchone()
                if row:
                    first, stamp = Path(row[0]), row[1]
                    if not stamp:
                        raise ValueError("相同请求在途或结果未明，先查原任务和落盘文件，未重导")
                    if first != output and os.path.lexists(output):
                        raise ValueError("另一个输出目标已存在，先核对原件，未重导")
                    if not first.is_absolute() or receipt(first) != stamp:
                        raise ValueError("原件与导出清单不符，未重导")
                    emit({"step": "export-reused", "receipt": stamp, "output": str(first)})
                    return 0
                if os.path.lexists(output):
                    raise ValueError("导出目标已存在，未重导")
                db.execute("INSERT INTO kingdee_exports(request,path) VALUES (?,?)", (key, str(output)))

            result = transfer()
            if result != 0:
                return result
            stamp = receipt(output)
            with db:
                updated = db.execute("UPDATE kingdee_exports SET receipt=? WHERE request=? AND path=? "
                                     "AND receipt IS NULL", (stamp, key, str(output)))
                if updated.rowcount != 1:
                    raise ValueError("导出后清单发生变化，核对原件，勿重试")
    except sqlite3.Error as exc:
        raise ValueError("导出清单冲突、锁定或不可用，先核对原任务及原件，勿重导") from exc
    emit({"step": "export-receipt", "receipt": stamp, "output": str(output)})
    return 0


def scoped_export(args):
    """Reuse a specific, caller-verified snapshot. Never cache files, infer freshness or replay an export."""
    from hashlib import sha256
    import os
    import environment
    from database import platform_settings
    from platform_auth import platform_credentials

    if (getattr(args, "mode", None) not in {"export", "export-zip", "trigger-export", "export-print",
                                           "download", "document", "preview"}
            or not getattr(args, "output", None) or getattr(args, "expect_dts", None)):
        raise ValueError("复用仅支持有 --output 的导出或下载。核验原生动作请按原命令执行")
    if not (args.export_snapshot or "").strip():
        raise ValueError("请用 --export-snapshot 指定已核实的版本及业务范围")
    output = args.output.absolute()
    reuse = args.reuse_export
    if output.is_symlink() or (reuse is not None and not output.is_file()):
        raise ValueError("缺少原导出文件或路径为链接，未重导")
    if args.export_log is not None and reuse is not None:
        raise ValueError("导出清单与显式回执不能同时指定")
    if args.export_log is None and reuse is None and output.exists():
        raise ValueError("导出目标已存在，请先核对原回执及文件，未重导")
    _, origin, account = platform_settings()
    username = os.environ.get(environment.setting_name("USERNAME"), "").strip()
    if not username:
        username, _ = platform_credentials()
    # Freeze arguments before transport selection changes the namespace.
    options = {key: value for key, value in vars(args).items()
               if key not in {"handler", "timeout", "verify_timeout", "output", "reuse_export", "export_log"}}
    if "task_space" in options and options.get("transport") != "cli":
        options["task_space"] = task_space(options["task_space"])
    context = [str(environment.PROJECT_ROOT), origin, account, username, options, output.suffix.lower(),
               profile().get("billExportFilters", {}).get(args.form, []) if args.command == "bill" else None]
    def receipt(path):
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError("导出结果缺失或为空，先检查原任务，未重试")
        return sha256(json.dumps([context, file_sha256(path)], sort_keys=True, default=str).encode()).hexdigest()

    if args.export_log is not None:
        key = sha256(json.dumps(context, sort_keys=True, default=str).encode()).hexdigest()
        return tracked_export(args.export_log, key, output, lambda: dispatch(args), receipt)
    if reuse is None:
        result = dispatch(args)
        if result != 0:
            return result
    stamp = receipt(output)
    if reuse is not None and stamp != reuse:
        raise ValueError("导出回执与当前范围或文件内容不符，未重导")
    emit({"step": "export-reused" if reuse is not None else "export-receipt", "receipt": stamp,
          "output": str(output)})
    return 0


def dispatch(args):
    if hasattr(args, "handler"):
        return args.handler(args)
    return {"metadata": metadata, "bill": bill, "template": template,
            "resource": resource, "logs": monitor_logs, "query-template": query_template,
            "junit": junit, "api-metadata": api_metadata,
            "schedule-detect": schedule_detect, "workflow-check": workflow_check,
            "conversion-check": conversion_check,
            "integration-menu": list_integration_menu}[args.command](args)


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        check_operation(args)
        if args.timeout < 1 or args.verify_timeout < 0:
            parser.error("超时参数必须是有效秒数")
        if args.command == "bill" and args.mode == "import" and (
                not args.xlsx.is_file() or args.xlsx.suffix.lower() != ".xlsx"):
            parser.error("请传入已存在的 XLSX 文件")
        if any(getattr(args, key, None) is not None for key in ("export_snapshot", "reuse_export", "export_log")):
            return scoped_export(args)
        return dispatch(args)
    except (ValueError, ImportError, OSError, BadZipFile, ParseError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    from cli_dependencies import enable_cli_dependencies
    enable_cli_dependencies()
    sys.exit(main())
