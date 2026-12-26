"""Save and read integration plans used by candidate-key conversions."""
from datetime import datetime
import json
from pathlib import Path
import re
from time import monotonic, sleep
from zoneinfo import ZoneInfo

from database import route_database, cursor
from integrationattachments import plan_readback_matches
from integrationbatches import add_batch_mode, latest_stage_id, show_batches, validate_source_batch, wait_for_batch
from integrationlogs import add_execution_modes, add_timestamp_list_mode, read_execution_detail
from integrationobjects import integration_entity
from integrationscheduler import execution_report
from integrationtimestamps import add_trigger_tracking, trigger_tracking_options
from runner import export_integration_resource, invoke
from valuerules import find_rule, source_ids
from webapi_transfer import add_dts_import_options, webapi_import_dts, webapi_import_results


PLAN_OPTIONS = {"remark": str, "record_oid_mappings": bool, "record_oid_log": bool,
                "supports_file_copy": bool, "use_src_att_create_time": bool}
TRIGGER_OPTIONS = {"thread_ubound": int, "batch_size": int, "tasksize": int, "retry_count_str": int,
                   "retry_interval": int, "mutex_name": str, "remark": str}
SCHEDULE_INTERVALS = ("1", "2", "3", "5", "10", "20", "30", "60", "d", "w", "m", "d1", "0")
TRIGGER_CREATE_TYPES = {"trigger-create-manual": "manual", "trigger-create-auto": "auto",
                        "trigger-create-event": "event"}


def add_data_integration_command(commands):
    menu = commands.add_parser("data-integration", help="配置或回读数据集成方案")
    modes = menu.add_subparsers(dest="mode", required=True)
    wizard = modes.add_parser("wizard-check", help="加载原生向导并核对源和目标选择")
    for side in ("source", "target"):
        wizard.add_argument(f"--{side}-system", help="DEV 系统配置编码")
        wizard.add_argument(f"--{side}-entity", help="该系统已同步的 DEV 实体标识")
    wizard.add_argument("--timeout", type=int, default=65)
    wizard.set_defaults(verify_timeout=0, handler=check_data_integration_wizard)
    for mode in ("create", "wizard-create", "show", "export"):
        parser = modes.add_parser(mode)
        parser.add_argument("code")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(verify_timeout=0, handler=run_data_integration)
    for mode in ("create", "wizard-create"):
        modes.choices[mode].add_argument("config", type=Path, help="包含源和目标对象及映射的 JSON 文件")
    modes.choices["export"].add_argument("--output", type=Path, help="指定路径保留原生 DTS 文件")
    for mode in ("import-dts", "import-results"):
        parser = modes.add_parser(mode)
        parser.add_argument("code")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(handler=run_data_integration)
    modes.choices["import-results"].set_defaults(verify_timeout=0)
    add_dts_import_options(modes)
    for mode in (*TRIGGER_CREATE_TYPES, "trigger-show", "trigger-enable",
                 "trigger-disable", "trigger-run", "trigger-executions", "trigger-wait", "trigger-export"):
        parser = modes.add_parser(mode)
        parser.add_argument("code")
        parser.add_argument("--timeout", type=int, default=65)
        parser.set_defaults(verify_timeout=0, handler=run_trigger)
    modes.choices["trigger-export"].add_argument("--output", type=Path, help="指定路径保留原生 DTS 文件")
    modes.choices["trigger-executions"].add_argument("--scheduler", action="store_true", help="同时回读定时任务的注册、触发和作业状态")
    for mode in TRIGGER_CREATE_TYPES:
        add = modes.choices[mode]
        add.add_argument("name")
        add.add_argument("--plan", required=True)
        add.add_argument("--thread-limit", type=int)
        add.add_argument("--batch-size", type=int)
        add.add_argument("--retry-count", type=int)
        add.add_argument("--retry-interval", type=int)
        add.add_argument("--mutex")
        add.add_argument("--remark")
        add_trigger_tracking(add)
    auto = modes.choices["trigger-create-auto"]
    auto.add_argument("--interval", required=True, choices=SCHEDULE_INTERVALS, help="数字表示每小时次数，d 每天，w 每周，m 每月，d1 服务器凌晨一点，0 自定义")
    auto.add_argument("--cron", help="仅执行频率为 0（自定义）时使用")
    auto.add_argument("--start", required=True, help="带时区的 ISO 8601 启用时间")
    auto.add_argument("--end", required=True, help="带时区的 ISO 8601 失效时间")
    modes.choices["trigger-create-manual"].add_argument("--source-batch-size", type=int, help="源单批量大小，0 表示不分批")
    modes.choices["trigger-create-event"].add_argument("--event", action="append", required=True,
                                                       help="源集成对象已登记的触发事件编码，可重复提供")
    for mode in ("trigger-run", "trigger-wait"):
        launch = modes.choices[mode]
        launch.add_argument("--verify-timeout", type=int, default=300)
        launch.add_argument("--expect-count", type=int)
        launch.add_argument("--expect-batches", type=int, help="断言分批子执行数量")
    add_execution_modes(modes, run_trigger)
    add_timestamp_list_mode(modes)
    add_batch_mode(modes, run_trigger)


def check_data_integration_wizard(args):
    fields = (args.source_system, args.source_entity, args.target_system, args.target_entity)
    if not any(fields):
        invoke("data-integration-wizard-check", args.timeout, context={})
        return 0
    if not all(fields):
        raise ValueError("请同时指定源和目标的系统编码、实体标识")
    ids = source_ids(args.source_system, args.target_system)
    context = {}
    for side in ("source", "target"):
        system = getattr(args, side + "_system")
        entity = integration_entity(system, getattr(args, side + "_entity"))
        if not entity or str(entity["initialized"]) != "1" or not entity["properties"]:
            raise ValueError(f"请先同步向导的{('源' if side == 'source' else '目标')}实体")
        context[side] = {"system": {"code": system, "id": ids[system]}, "entity": entity}
    invoke("data-integration-wizard-check", args.timeout, context=context)
    return 0


def read_plan(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT p.fid::text AS id, p.fnumber AS code, l.fname AS name, p.fmode AS mode, p.fenable AS enabled,
                   s.fnumber AS source_system, t.fnumber AS target_system,
                   ss.ffull_name AS source_entity, tt.ffull_name AS target_entity, trim(p.fremark) AS remark,
                   p.frecord_oid_mappings = '1' AS record_oid_mappings, p.frecord_oid_log = '1' AS record_oid_log,
                   p.fsupports_file_copy = '1' AS supports_file_copy, p.fuse_src_att_create_time = '1' AS use_src_att_create_time
            FROM public.t_iscb_data_copy p
            LEFT JOIN public.t_iscb_data_copy_l l ON l.fid = p.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_isc_datasource s ON s.fid = p.fdata_source
            LEFT JOIN public.t_isc_datasource t ON t.fid = p.fdata_target
            LEFT JOIN public.t_isc_dataschema ss ON ss.fid = p.fsource_schema
            LEFT JOIN public.t_isc_dataschema tt ON tt.fid = p.ftarget_schema
            WHERE p.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
        if len(rows) > 1:
            raise ValueError("数据集成方案编码没有唯一匹配")
        if not rows:
            return None
        plan = dict(rows[0])
        query.execute("""
            SELECT trim(m.fmapping_src_column) AS source, trim(m.fmapping_tar_column) AS target,
                   trim(m.ffixed_value) AS fixed, m.fcandidate_key = '1' AS candidate,
                   COALESCE(r.fnumber, '') AS rule
            FROM public.t_iscb_data_copy_mapping m
            LEFT JOIN public.t_isc_value_conver_rule r ON r.fid = m.fvalue_conver_rule
            WHERE m.fid = %s ORDER BY m.fseq
        """, (plan["id"],))
        plan["mappings"] = [dict(row) for row in query if row["target"]]
        query.execute("""
            SELECT trim(ffilter_column) AS field, trim(fcompare) AS comparison, trim(fvalue_fixed) AS value
            FROM public.t_iscb_data_copy_filters WHERE fid = %s ORDER BY fseq
        """, (plan["id"],))
        plan["filters"] = [dict(row) for row in query if row["field"]]
        query.execute("""
            SELECT trim(fsort_field) AS field, trim(fcombofield) AS direction
            FROM public.t_iscb_data_copy_sort WHERE fid = %s ORDER BY fseq
        """, (plan["id"],))
        plan["sort"] = [dict(row) for row in query if row["field"]]
        query.execute("""
            SELECT trim(ftar_action_number) AS operation, trim(ftar_action_type) AS type,
                   trim(ftar_action_params) AS params
            FROM public.t_isc_data_copy_tar_act WHERE fid = %s AND trim(ftar_action_number) <> ''
            ORDER BY fseq, fentryid
        """, (plan["id"],))
        plan["target_actions"] = [dict(row) for row in query]
    return plan


def required_string(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"请填写{label}")
    return value


def plan_context(code, config):
    if not isinstance(config, dict):
        raise ValueError("数据集成方案配置须为 JSON 对象")
    if set(config) - {"name", "source_system", "target_system", "source_entity", "target_entity", "mode",
                      "mappings", "filters", "sort", "options", "target_actions"}:
        raise ValueError("数据集成方案含尚未支持的配置项")
    name = required_string(config.get("name"), "方案名称")
    source = required_string(config.get("source_system"), "源系统")
    target = required_string(config.get("target_system"), "目标系统")
    source_form = required_string(config.get("source_entity"), "源对象")
    target_form = required_string(config.get("target_entity"), "目标对象")
    source_object = integration_entity(source, source_form)
    target_object = integration_entity(target, target_form)
    if not source_object or not target_object or not source_object["properties"] or not target_object["properties"]:
        raise ValueError("请先同步源和目标的 DEV 实体集成对象属性")
    mode = config.get("mode", "BreakOnError")
    if mode not in {"BreakOnError", "ResumeOnError", "RequiresTransaction"}:
        raise ValueError("数据集成方案模式无效")
    mappings, filters, sorting = config.get("mappings"), config.get("filters", []), config.get("sort", [])
    options = config.get("options", {})
    if not isinstance(mappings, list) or not mappings or not isinstance(filters, list) or not isinstance(sorting, list):
        raise ValueError("请配置至少一条映射，过滤条件和排序使用数组")
    if not isinstance(options, dict) or any(key not in PLAN_OPTIONS or type(value) is not PLAN_OPTIONS[key]
                                            for key, value in options.items()):
        raise ValueError("数据集成方案选项包含尚未支持的字段或值类型")
    normalized = []
    rules = []
    for row in mappings:
        if not isinstance(row, dict) or set(row) - {"source", "target", "fixed", "candidate", "rule"}:
            raise ValueError("映射行包含无法验证的参数")
        destination = required_string(row.get("target"), "目标字段")
        origin, fixed = row.get("source", ""), row.get("fixed", "")
        candidate = row.get("candidate", False)
        if not isinstance(origin, str) or not isinstance(fixed, str) or type(candidate) is not bool or not (origin or fixed):
            raise ValueError("映射须提供源字段或直接赋值，候选键须为布尔值")
        rule = row.get("rule", "")
        if not isinstance(rule, str):
            raise ValueError("值转换规则编码须为字符串")
        if rule:
            reference = find_rule(rule)
            if not reference or reference["source"] != source or reference["target"] != target:
                raise ValueError("映射关联的值转换规则与方案源和目标不一致")
            rules.append({"row": len(normalized), "code": rule, "id": reference["id"]})
        normalized.append({"target": destination, "source": origin, "fixed": fixed, "candidate": candidate, "rule": rule})
    for row in filters:
        if not isinstance(row, dict) or set(row) != {"field", "comparison", "value"}:
            raise ValueError("过滤行必须提供 field、comparison 和 value")
        for key in row:
            required_string(row[key], f"过滤参数 {key}")
    for row in sorting:
        if not isinstance(row, dict) or set(row) != {"field", "direction"} or row["direction"] not in ("ASC", "DESC"):
            raise ValueError("排序行须提供 field 和方向 ASC 或 DESC")
        required_string(row["field"], "排序字段")
    ids = source_ids(source, target)
    actions = plan_target_actions(target_object, config.get("target_actions", []))
    expected = {"name": name, "mode": mode, "source_system": source, "target_system": target,
                "source_entity": source_form, "target_entity": target_form, "mappings": normalized,
                "filters": filters, "sort": sorting, **options}
    context = {"code": code, "name": name, "mode": mode, "mappings": normalized, "filters": filters,
               "sort": sorting, "options": options, "rules": rules,
               "targetActions": actions,
               "source": {"code": source, "id": ids[source]}, "target": {"code": target, "id": ids[target]},
               "sourceObject": source_object, "targetObject": target_object}
    if "target_actions" in config:
        expected["target_actions"] = actions
    return context, expected


def plan_target_actions(target, configured):
    if not isinstance(configured, list):
        raise ValueError("目标操作须为数组")
    if not configured:
        return []
    with cursor(route_database("eip")) as query:
        query.execute("SELECT trim(fnumber) AS operation, trim(ftype) AS type FROM public.t_isc_dataoperation WHERE fid = %s",
                      (target["id"],))
        available = {}
        for row in query:
            available.setdefault(row["operation"], []).append(row["type"])
    result = []
    for entry in configured:
        if not isinstance(entry, dict) or set(entry) - {"operation", "params"}:
            raise ValueError("目标操作仅支持 operation 和 params")
        operation = required_string(entry.get("operation"), "目标操作编码")
        options = available.get(operation, [])
        if len(options) != 1:
            raise ValueError("目标实体没有唯一的操作编码：" + operation)
        params = entry.get("params")
        if params is not None and (not isinstance(params, dict) or any(
                not key.strip() or not isinstance(value, str) for key, value in params.items())):
            raise ValueError("目标操作参数须为字符串键值对象，例如 {\"autogeneratebillno\":\"false\"}")
        serialized = json.dumps(params, ensure_ascii=False, separators=(",", ":")) if params is not None else ""
        result.append({"operation": operation, "type": options[0], "params": serialized})
    return result


def run_data_integration(args):
    if not re.fullmatch(r"[\w.-]{1,80}", args.code):
        raise ValueError("数据集成方案编码无效")
    if args.mode == "import-dts":
        return webapi_import_dts(args, read_plan, entity="isc_data_copy", prefix="data-integration")
    if args.mode == "import-results":
        return webapi_import_results(args, entity="isc_data_copy", prefix="data-integration")
    plan = read_plan(args.code)
    if args.mode in {"create", "wizard-create"}:
        if plan:
            raise ValueError("方案编码已存在，请先核对当前配置")
        config = json.loads(args.config.read_text(encoding="utf-8"))
        trigger_present = args.mode == "wizard-create" and isinstance(config, dict) and "wizard_trigger" in config
        trigger_config = config.pop("wizard_trigger") if trigger_present else None
        settings, expected = plan_context(args.code, config)
        target_id = settings["targetObject"]["id"]
        wizard_trigger = plan_wizard_trigger(trigger_config, settings["sourceObject"]) if trigger_present else None
        if args.mode == "wizard-create":
            if not any(row["candidate"] for row in settings["mappings"]):
                raise ValueError("向导保存需要至少一个主表候选键")
            settings = {"plan": settings,
                        "source": {"system": settings["source"], "entity": settings["sourceObject"]},
                        "target": {"system": settings["target"], "entity": settings["targetObject"]}}
            if wizard_trigger:
                settings["trigger"] = wizard_trigger
            invoke("data-integration-wizard-create", args.timeout, context=settings)
        else:
            invoke("data-integration-create", args.timeout, context=settings)
        plan = read_plan(args.code)
        if not plan_readback_matches(plan, expected, target_id):
            raise ValueError("DEV 数据集成方案配置回读未与输入一致")
        if wizard_trigger:
            trigger = read_trigger(wizard_trigger["code"])
            expected_trigger = {"name": wizard_trigger["name"], "type": wizard_trigger["type"], "plan_id": plan["id"],
                                **wizard_trigger["options"]}
            if (not trigger or any(trigger[key] != value for key, value in expected_trigger.items())
                    or wizard_trigger["type"] == "auto" and not trigger["schedule"]):
                raise ValueError("DEV 向导启动方案回读未与输入一致")
            print(json.dumps({"step": "data-integration-wizard-trigger-readback", **trigger}, ensure_ascii=False))
    if not plan:
        raise ValueError("目标环境中没有该数据集成方案")
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, "isc_data_copy", plan["id"], args.code)
    print(json.dumps({"step": "data-integration-plan-readback", **plan}, ensure_ascii=False))
    return 0


def plan_wizard_trigger(config, source):
    if not isinstance(config, dict) or set(config) - {"code", "name", "type", "options", "schedule", "events"}:
        raise ValueError("向导内启动方案支持 code、name、type、options、schedule 和 events")
    code = required_string(config.get("code"), "启动方案编码")
    name = required_string(config.get("name"), "启动方案名称")
    if not re.fullmatch(r"[\w.-]{1,80}", code) or read_trigger(code):
        raise ValueError("启动方案编码无效或已经存在")
    options = config.get("options", {})
    if not isinstance(options, dict) or any(key not in TRIGGER_OPTIONS or type(value) is not TRIGGER_OPTIONS[key]
                                            for key, value in options.items()):
        raise ValueError("向导启动方案选项含尚未支持的字段或值类型")
    options = {key: str(value) if key in {"retry_count_str", "retry_interval"} else value
               for key, value in options.items()}
    kind = config.get("type", "manual")
    if kind not in TRIGGER_CREATE_TYPES.values():
        raise ValueError("向导内支持人工、定时和事件启动类型")
    if "tasksize" in options:
        validate_source_batch(kind, options["tasksize"])
    if kind == "auto":
        schedule = config.get("schedule")
        if not isinstance(schedule, dict) or set(schedule) - {"start", "end", "interval", "cron"}:
            raise ValueError("向导定时启动须提供起止时间、频率和适用的 Cron")
        options.update(schedule_values(schedule.get("start"), schedule.get("end"),
                                       schedule.get("interval"), schedule.get("cron")))
    elif "schedule" in config:
        raise ValueError("schedule 仅适用于定时启动")
    if kind == "event":
        options["events"] = trigger_events(source, config.get("events"))
    elif "events" in config:
        raise ValueError("events 仅适用于事件启动")
    return {"code": code, "name": name, "type": kind, "options": options}


def read_trigger(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT t.fid::text AS id, t.fnumber AS code, l.fname AS name, p.fnumber AS plan,
                   t.fdata_copy::text AS plan_id, t.fenable AS enabled, t.ftrigger_type AS type,
                   t.fthread_ubound AS thread_ubound, t.fbatch_size AS batch_size, t.ftasksize AS tasksize,
                   t.fmutex_name AS mutex_name,
                   t.fretry_count_str AS retry_count_str, t.fretry_interval AS retry_interval, t.fremark AS remark,
                   trim(t.finterval) AS interval, trim(t.fschedule) AS schedule, trim(t.fjob_schedule) AS job_schedule,
                   trim(both ',' from trim(t.fevents)) AS events,
                   trim(t.ftimestamp_field) AS timestamp_field, t.ftrace_all = '1' AS trace_all,
                   to_char(t.fvalidated_time, 'YYYY-MM-DD HH24:MI:SS') AS validated_time,
                   to_char(t.fexpired_time, 'YYYY-MM-DD HH24:MI:SS') AS expired_time
            FROM public.t_isc_data_copy_trigger t
            LEFT JOIN public.t_isc_data_copy_trigger_l l ON l.fid = t.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_iscb_data_copy p ON p.fid = t.fdata_copy
            WHERE t.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("启动方案编码没有唯一匹配")
    return dict(rows[0]) if rows else None


def trigger_executions(trigger):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, fnumber AS code, fstate AS state, ftotal_count AS total,
                   fsuccess_count AS success, ffailed_count AS failed, fignored_count AS ignored,
                   fstart_time::text AS started, fend_time::text AS ended
            FROM public.t_isc_data_copy_execution
            WHERE fdata_copy_trigger = %s AND fdata_copy_schama = %s ORDER BY fcreatetime DESC LIMIT 20
        """, (trigger["id"], trigger["plan_id"]))
        return [dict(row) for row in query.fetchall()]


def run_trigger(args):
    if not re.fullmatch(r"[\w.-]{1,80}", args.code):
        raise ValueError("启动方案编码无效")
    trigger = read_trigger(args.code)
    if args.mode in TRIGGER_CREATE_TYPES:
        if trigger:
            raise ValueError("启动方案编码已存在，请回读当前配置")
        plan = read_plan(args.plan)
        if not plan or plan["enabled"] != "1":
            raise ValueError("DEV 中没有该启用的数据集成方案")
        values = {"thread_ubound": args.thread_limit, "batch_size": args.batch_size,
                  "retry_count_str": args.retry_count, "retry_interval": args.retry_interval,
                  "mutex_name": args.mutex, "remark": args.remark}
        options = {key: value for key, value in values.items() if value is not None} | trigger_tracking_options(args, plan)
        for key in {"retry_count_str", "retry_interval"} & options.keys():
            options[key] = str(options[key])
        kind = TRIGGER_CREATE_TYPES[args.mode]
        if getattr(args, "source_batch_size", None) is not None:
            validate_source_batch(kind, args.source_batch_size)
            options["tasksize"] = args.source_batch_size
        if kind == "auto":
            options.update(schedule_options(args))
        if kind == "event":
            source = integration_entity(plan["source_system"], plan["source_entity"])
            options["events"] = trigger_events(source, args.event)
        invoke("data-trigger-create", args.timeout, context={"code": args.code, "name": args.name,
               "type": kind, "plan": {"code": plan["code"], "id": plan["id"]}, "options": options})
        trigger = read_trigger(args.code)
        expected = {"name": args.name, "plan": args.plan, "type": kind, **options}
        if (not trigger or any(trigger[key] != value for key, value in expected.items())
                or kind == "auto" and not trigger["schedule"]):
            raise ValueError("DEV 启动方案配置回读未与输入一致")
    if not trigger:
        raise ValueError("DEV 中没有该启动方案")
    if args.mode == "trigger-export":
        return export_integration_resource(args.output, args.timeout, "isc_data_copy_trigger", trigger["id"], args.code)
    if args.mode in {"trigger-enable", "trigger-disable"}:
        enable = args.mode == "trigger-enable"
        expected_state = "1" if enable else "0"
        if trigger["enabled"] != expected_state:
            invoke("data-trigger-status", args.timeout, context={**trigger, "enable": enable})
            trigger = read_trigger(args.code)
            if not trigger or trigger["enabled"] != expected_state:
                raise ValueError("DEV 启动方案状态回读未确认")
    if args.mode == "trigger-run":
        return execute_trigger(trigger, args)
    if args.mode == "trigger-wait":
        if trigger["tasksize"]:
            return wait_for_batch(trigger, args)
        if args.expect_batches is not None:
            raise ValueError("只有设置源单批量大小的启动方案可断言分批数")
        return wait_for_trigger(trigger, args, set(), latest=True)
    if args.mode == "trigger-batches":
        return show_batches(trigger, args)
    if args.mode == "trigger-executions":
        print(json.dumps(execution_report(trigger, trigger_executions(trigger), args.scheduler), ensure_ascii=False))
        return 0
    if args.mode.startswith("execution-"):
        return read_execution_detail(trigger, args)
    print(json.dumps({"step": "data-integration-trigger-readback", **trigger}, ensure_ascii=False))
    return 0


def schedule_options(args):
    return schedule_values(args.start, args.end, args.interval, args.cron)


def trigger_events(source, events):
    if not source or not isinstance(events, list) or not events or any(
            not isinstance(event, str) or not event.strip() or event != event.strip() or "," in event for event in events):
        raise ValueError("事件启动须指定已登记的源事件编码")
    if len(set(events)) != len(events):
        raise ValueError("源事件编码不能重复")
    with cursor(route_database("eip")) as query:
        query.execute("SELECT trim(fnumber) AS code FROM public.t_isc_dataevent WHERE fid = %s AND trim(fnumber) = ANY(%s)",
                      (source["id"], events))
        registered = [row["code"] for row in query]
    if sorted(registered) != sorted(events):
        raise ValueError("源集成对象没有唯一登记指定的触发事件")
    return ",".join(events)


def schedule_values(start, end, interval, cron):
    if not isinstance(start, str) or not isinstance(end, str) or interval not in SCHEDULE_INTERVALS:
        raise ValueError("定时启动须提供带时区的起止时间和有效频率")
    start, end = datetime.fromisoformat(start), datetime.fromisoformat(end)
    if start.utcoffset() is None or end.utcoffset() is None or start >= end:
        raise ValueError("启动和失效时间须包含时区，且结束晚于开始")
    if (cron is not None and not isinstance(cron, str)) or (interval == "0") != bool(cron):
        raise ValueError("执行频率为 0 时须填写自定义 Cron 规则")
    timezone = ZoneInfo("Asia/Shanghai")
    values = {"validated_time": start.astimezone(timezone).strftime("%Y-%m-%d %H:%M:%S"),
              "expired_time": end.astimezone(timezone).strftime("%Y-%m-%d %H:%M:%S"), "interval": interval}
    if cron:
        values["schedule"] = cron
    return values


def execute_trigger(trigger, args):
    if trigger["enabled"] != "1" or trigger["type"] != "manual":
        raise ValueError("立即执行仅支持已启用的人工启动方案")
    if trigger["tasksize"]:
        previous = latest_stage_id(trigger)
        invoke("data-trigger-run", args.timeout, context=trigger)
        return wait_for_batch(trigger, args, previous)
    if args.expect_batches is not None:
        raise ValueError("只有设置源单批量大小的启动方案可断言分批数")
    before = {row["id"] for row in trigger_executions(trigger)}
    invoke("data-trigger-run", args.timeout, context=trigger)
    return wait_for_trigger(trigger, args, before)


def wait_for_trigger(trigger, args, before, latest=False):
    deadline = monotonic() + args.verify_timeout
    while True:
        new = [row for row in trigger_executions(trigger) if row["id"] not in before]
        if latest:
            new = new[:1]
        if len(new) > 1:
            raise ValueError("读到多个同时产生的执行结果，无法唯一确认本次执行")
        if new and new[0]["state"] in {"S", "F", "X", "P", "I"}:
            row = new[0]
            success = row["state"] == "S" and row["failed"] == 0
            if args.expect_count is not None:
                success = success and row["success"] == args.expect_count
            print(json.dumps({"step": "data-integration-execution-readback", **row, "passed": success}, ensure_ascii=False))
            return 0 if success else 1
        if monotonic() >= deadline:
            raise ValueError("未在等待期内回读到本次执行的终态，请先核对原执行再重试")
        sleep(1)
