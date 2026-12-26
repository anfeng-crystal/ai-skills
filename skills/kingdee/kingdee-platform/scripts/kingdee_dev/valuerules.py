"""Configure and exercise value-conversion rules on the DEV form."""
import json
from pathlib import Path
import re

from database import route_database, cursor
from time import monotonic, sleep
from runner import export_integration_resource, invoke

CREATE_TYPES = {"create-script": "script", "create-sql": "sql", "create-constant": "tlb",
                "create-composite": "composite", "create-java": "java", "create-mapping": "mapping",
                "create-candidate": "auto"}


def add_value_rule_command(commands):
    menu = commands.add_parser("value-rule", help="新增、回读或测试 DEV 值转换规则")
    modes = menu.add_subparsers(dest="mode", required=True)
    for mode in (*CREATE_TYPES, "show", "test", "export", "usages", "cache-show", "cache-delete", "mapping-sync",
                 "mapping-add", "mapping-auto"):
        parser = modes.add_parser(mode)
        parser.add_argument("code", help="值转换规则编码")
        parser.add_argument("--timeout", type=int, default=60)
        parser.set_defaults(verify_timeout=0, handler=run_rule)
    for mode, kind in CREATE_TYPES.items():
        create = modes.choices[mode]
        create.add_argument("name")
        create.add_argument("--source", required=True, help="源系统配置编码")
        create.add_argument("--target", required=True, help="目标系统配置编码")
        create.add_argument("--default-value", default="")
        create.add_argument("--cache", action="store_true", help="缓存转换结果")
        create.add_argument("--value-attribute", help="取值属性")
        if kind == "tlb":
            create.add_argument("--table", dest="body", required=True, type=Path, help="UTF-8 转换表，每行源值:目标值")
        elif kind == "composite":
            create.add_argument("--sub-rule", action="append", required=True, help="按执行顺序提供子规则编码")
        elif kind == "java":
            create.add_argument("--implementation", required=True, help="已加载的类名或微服务标识")
        elif kind in {"mapping", "auto"}:
            create.add_argument("--source-object", required=True, help="源集成对象编码")
            create.add_argument("--target-object", required=True, help="目标集成对象编码")
            create.add_argument("--mapping-type", choices=tuple(str(value) for value in range(1, 11)),
                                help="校验原生按源和目标对象生成的映射类型")
            if kind == "mapping":
                create.add_argument("--fuzzy", action="store_true", help="开启模糊匹配")
            else:
                create.add_argument("--plan", required=True, help="数据集成方案编码")
                create.add_argument("--trigger-on-miss", help="目标值不存在时执行的启动方案编码")
        else:
            flag = "--script" if kind == "script" else "--sql"
            create.add_argument(flag, dest="body", required=True, type=Path, help="UTF-8 规则源文件")
            create.add_argument("--remark", required=True, help="原生编辑器备注")
    test = modes.choices["test"]
    test.add_argument("--input", required=True, help="原生转换测试的输入值")
    modes.choices["export"].add_argument("--output", type=Path, help="指定路径保留原生 DTS 文件")
    usages = modes.choices["usages"]
    usages.add_argument("--kind", required=True, choices=("plan", "composite", "service-flow"))
    usages.add_argument("--expect", action="append", default=[], help="本页应有的关联编码")
    expected = test.add_mutually_exclusive_group()
    expected.add_argument("--expect", help="预期原生显示值。空值输出时使用 #{null}")
    expected.add_argument("--expect-error", help="预期包含在原生失败详情中的字面文本")
    for mode in ("cache-show", "cache-delete"):
        modes.choices[mode].add_argument("--input", required=True, help="缓存记录的完整源值")
    sync = modes.choices["mapping-sync"]
    sync.add_argument("--side", choices=("source", "target"), required=True)
    sync.add_argument("--expect-oid", action="append", required=True, help="同步后应出现的源或目标原始记录标识")
    sync.add_argument("--number-field")
    sync.add_argument("--name-field")
    sync.add_argument("--custom-field", action="append", default=[])
    for mode in ("mapping-add", "mapping-auto"):
        mapping = modes.choices[mode]
        mapping.add_argument("--source-oid", required=True)
        mapping.add_argument("--target-oid", required=True)
    modes.choices["mapping-auto"].add_argument("--expect-unmatched", action="store_true",
                                               help="原生任务完成后，断言源记录没有匹配到任何目标")


def find_rule(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT r.fid::text AS id, r.frule_type AS type, r.fstatus AS status, r.fenable AS enabled,
                   r.fdefault_value AS default_value, r.fiscached AS cached, l.fname AS name,
                   s.fnumber AS source, t.fnumber AS target, r.fvalue_attribute AS value_attribute,
                   r.fisc_script AS script_remark, r.fsql AS sql_remark, r.fclass_name AS implementation,
                   r.fsource_data_schema::text AS source_object, r.ftarget_data_schema::text AS target_object,
                   r.fdata_copy_schema::text AS plan, r.fdata_copy_trigger::text AS trigger,
                   r.fmapping_type AS mapping_type, r.fisfuzzymatch AS fuzzy, r.frun_copy_on_missed AS run_on_miss
            FROM public.t_isc_value_conver_rule r
            LEFT JOIN public.t_isc_value_conver_rule_l l ON l.fid = r.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_isc_datasource s ON s.fid = r.fsource_data_source
            LEFT JOIN public.t_isc_datasource t ON t.fid = r.ftarget_data_source
            WHERE r.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("值转换规则编码没有唯一匹配")
    return dict(rows[0]) if rows else None


def source_ids(source, target):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fnumber, fid::text AS id FROM public.t_isc_datasource WHERE fnumber = ANY(%s)",
                      (list({source, target}),))
        rows = query.fetchall()
    if len(rows) != len({source, target}) or {row["fnumber"] for row in rows} != {source, target}:
        raise ValueError("源或目标的 DEV 系统配置编码没有唯一匹配")
    return {row["fnumber"]: row["id"] for row in rows}


def run_rule(args):
    if not re.fullmatch(r"[\w.-]{1,80}", args.code):
        raise ValueError("值转换规则编码无效")
    row = find_rule(args.code)
    if args.mode in CREATE_TYPES:
        if row:
            raise ValueError("该规则已存在，请先查看实际配置")
        return create_rule(args)
    if not row:
        raise ValueError("没有找到该 DEV 值转换规则")
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, "isc_value_conver_rule", row["id"], args.code)
    if args.mode == "usages":
        invoke("value-rule-usages", args.timeout, context={"id": row["id"], "code": args.code,
               "kind": args.kind, "expected": args.expect})
        return 0
    if args.mode in {"cache-show", "cache-delete"}:
        return run_cache(args, row["id"])
    if args.mode in {"mapping-sync", "mapping-add", "mapping-auto"}:
        if row["type"] != "mapping":
            raise ValueError("该操作只适用于人工映射规则")
        return operate_manual_mapping(args, row)
    if args.mode == "test":
        trace = invoke("value-rule-test", args.timeout, context={"id": row["id"], "code": args.code,
                       "caseInput": args.input, "expectedError": args.expect_error})
        if args.expect_error is not None:
            return 0 if any(step.get("step") == "value-rule-expected-error" for step in trace) else 1
        result = next((step["output"] for step in trace if step.get("step") == "value-rule-result"), None)
        if result is None or args.expect is not None and args.expect != result:
            raise ValueError("平台转换结果与预期不符")
        return 0
    print(json.dumps({"code": args.code, **row}, ensure_ascii=False))
    return 0


def mapping_records(schema, oids):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT d.fid::text AS id, d.foid AS oid, d.fnumber AS code, l.fname AS name
            FROM public.t_iscb_basic_data d
            LEFT JOIN public.t_iscb_basic_data_l l ON l.fid = d.fid AND l.flocaleid = 'zh_CN'
            WHERE d.fdataschema = %s AND d.foid = ANY(%s)
        """, (schema, oids))
        rows = [dict(row) for row in query]
    if len({row["oid"] for row in rows}) != len(rows):
        raise ValueError("映射模型中存在重复原始记录标识")
    return {row["oid"]: row for row in rows}


def operate_manual_mapping(args, rule):
    context = {"id": rule["id"], "code": args.code}
    if args.mode == "mapping-sync":
        schema = rule[args.side + "_object"]
        if len(args.custom_field) > 3:
            raise ValueError("映射模型最多支持三个自定义字段")
        fields = {"number_field": args.number_field, "name_field": args.name_field,
                  **{f"custom_field_{index}": value for index, value in enumerate(args.custom_field, 1)}}
        invoke("value-mapping-sync", args.timeout, context={**context, "side": args.side,
               "fields": {key: value for key, value in fields.items() if value is not None}})
        deadline = monotonic() + args.timeout
        while monotonic() < deadline:
            rows = mapping_records(schema, args.expect_oid)
            if set(rows) == set(args.expect_oid):
                verify_mapping_fields(schema, fields)
                print(json.dumps({"step": "value-mapping-sync-readback", "side": args.side,
                                  "records": len(rows)}, ensure_ascii=False))
                return 0
            sleep(1)
        raise ValueError("未读到本次同步应产生的原始记录标识")

    source = mapping_records(rule["source_object"], [args.source_oid]).get(args.source_oid)
    target = mapping_records(rule["target_object"], [args.target_oid]).get(args.target_oid)
    if not source or not target:
        raise ValueError("源或目标原始记录尚未同步")
    before = read_mapping_pair(rule["id"], args.source_oid, args.target_oid)
    if before:
        raise ValueError("指定映射已存在，请先回读确认")
    if args.mode == "mapping-auto":
        return run_auto_mapping(args, rule["id"], target["id"], context)
    invoke("value-mapping-add", args.timeout, context={**context, "sourceData": source, "targetData": target})
    after = read_mapping_pair(rule["id"], args.source_oid, args.target_oid)
    if len(after) != 1 or after[0]["target_reference"] != target["id"]:
        raise ValueError("DEV 未回读到唯一的人工映射及目标引用")
    print(json.dumps({"step": "value-mapping-pair-readback", "code": args.code, "passed": True}, ensure_ascii=False))
    return 0


def run_auto_mapping(args, rule_id, target_id, context):
    prior = latest_mapping_job(rule_id)
    invoke("value-mapping-auto", args.timeout, context=context)
    result = latest_mapping_job(rule_id)
    if not result or prior and result["id"] == prior["id"] or result["status"] != "2":
        raise ValueError("未回读到本次自动匹配成功的执行日志")
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT trim(ftarget_id) AS target_oid, ftarget_data::text AS target_reference
            FROM public.t_isc_mapping_data WHERE fmapping_rule = %s AND trim(fsource_id) = %s LIMIT 2
        """, (rule_id, args.source_oid))
        rows = [dict(row) for row in query]
    if args.expect_unmatched:
        passed = len(rows) == 1 and not rows[0]["target_oid"] and rows[0]["target_reference"] in (None, "0")
    else:
        passed = rows == [{"target_oid": args.target_oid, "target_reference": target_id}]
    print(json.dumps({"step": "value-mapping-pair-auto-readback", "code": args.code, "passed": passed,
                      "expect_unmatched": args.expect_unmatched, "job": result}, ensure_ascii=False))
    return 0 if passed else 1


def latest_mapping_job(rule_id):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, trim(fstatus) AS status, ftotal_count AS total, fexec_count AS processed
            FROM public.t_isc_sync_data_log WHERE fmapping_rule = %s ORDER BY fid DESC LIMIT 1
        """, (rule_id,))
        row = query.fetchone()
    return dict(row) if row else None


def verify_mapping_fields(schema, requested):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT trim(fnumber_field) AS number_field, trim(fname_field) AS name_field,
                   trim(fcus_field1) AS custom_field_1, trim(fcus_field2) AS custom_field_2,
                   trim(fcus_field3) AS custom_field_3
            FROM public.t_iscb_base_schema WHERE fdata_schema = %s LIMIT 2
        """, (schema,))
        models = [dict(row) for row in query]
    if len(models) != 1 or any(models[0][key] != value for key, value in requested.items() if value is not None):
        raise ValueError("DEV 映射模型字段配置回读不一致")


def read_mapping_pair(rule, source, target):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT ftarget_data::text AS target_reference FROM public.t_isc_mapping_data
            WHERE fmapping_rule = %s AND trim(fsource_id) = %s AND trim(ftarget_id) = %s LIMIT 2
        """, (rule, source, target))
        return [dict(row) for row in query]


def create_rule(args):
    kind = CREATE_TYPES[args.mode]
    body = args.body.read_text(encoding="utf-8").rstrip() if hasattr(args, "body") else None
    remark = getattr(args, "remark", None)
    if body is not None and (not body.strip() or len(body.encode("utf-8")) > 16_384):
        raise ValueError("请提供非空规则内容，内容最大 16 KB")
    if remark is not None and not remark.strip():
        raise ValueError("请提供非空规则内容和必填的编辑器备注，内容最大 16 KB")
    ids = source_ids(args.source, args.target)
    settings = {"code": args.code, "name": args.name, "remark": remark, "script": body, "kind": kind,
                "cache": args.cache, "defaultValue": args.default_value,
                "source": {"code": args.source, "id": ids[args.source]},
                "target": {"code": args.target, "id": ids[args.target]}}
    if args.value_attribute is not None:
        settings["valueAttribute"] = args.value_attribute
    if kind == "composite":
        settings["subRules"] = []
        for code in args.sub_rule:
            sub_rule = find_rule(code)
            if not sub_rule or str(sub_rule["enabled"]) != "1":
                raise ValueError(f"子规则不存在或未启用：{code}")
            settings["subRules"].append({"code": code, "id": sub_rule["id"]})
    if kind == "java":
        if not args.implementation.strip():
            raise ValueError("请输入 Java 类名或微服务标识")
        settings["implementation"] = args.implementation
    if kind in {"mapping", "auto"}:
        settings["mapping"] = mapping_resources(args, kind, ids)
    invoke("value-rule-create", args.timeout, context=settings)
    row = find_rule(args.code)
    if not row:
        raise ValueError("未找到本次保存的值转换规则")
    actual = {"type": row["type"], "name": row["name"], "source": row["source"], "target": row["target"],
              "default_value": (row["default_value"] or "").rstrip(),
              "cached": str(row["cached"]).lower() in {"1", "true"}}
    expected = {"type": kind, "name": args.name, "source": args.source, "target": args.target,
                "default_value": args.default_value, "cached": args.cache}
    if remark is not None:
        attribute = "script_remark" if kind == "script" else "sql_remark"
        actual[attribute] = (row[attribute] or "").rstrip()
        expected[attribute] = remark
    if args.value_attribute is not None:
        actual["value_attribute"] = (row["value_attribute"] or "").rstrip()
        expected["value_attribute"] = args.value_attribute
    if kind == "java":
        actual["implementation"] = (row["implementation"] or "").rstrip()
        expected["implementation"] = args.implementation
    if kind in {"mapping", "auto"}:
        verify_mapping(row, settings["mapping"])
    if actual != expected:
        raise ValueError("规则已提交，数据库回读与输入配置不一致")
    if kind == "composite":
        verify_sub_rules(row["id"], settings["subRules"])
    elif body is not None:
        invoke("value-rule-reload-script", args.timeout, context={**settings, "id": row["id"]})
    print(json.dumps({"step": "value-rule-readback", "code": args.code, "passed": True}, ensure_ascii=False))
    return 0


def verify_sub_rules(rule_id, sub_rules):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fsub_rule::text AS id FROM public.t_isc_value_conv_sub_rule "
                      "WHERE fid = %s ORDER BY fseq", (rule_id,))
        actual_ids = [row["id"] for row in query.fetchall()]
    if actual_ids != [rule["id"] for rule in sub_rules]:
        raise ValueError("组合规则分录没有按指定顺序保存")


def mapping_resources(args, kind, systems):
    with cursor(route_database("eip")) as query:
        def unique(message):
            rows = query.fetchall()
            if len(rows) != 1:
                raise ValueError(message)
            return dict(rows[0])

        mapping = {"type": args.mapping_type}
        for side in ("source", "target"):
            query.execute("SELECT fid::text AS id, fnumber AS code FROM public.t_isc_dataschema "
                          "WHERE fnumber = %s AND fgroupid = %s AND fenable = '1' LIMIT 2",
                          (getattr(args, side + "_object"), systems[getattr(args, side)]))
            mapping[side] = unique("集成对象不存在或与系统连接不匹配")
        if kind == "mapping":
            mapping["fuzzy"] = args.fuzzy
        else:
            query.execute("SELECT fid::text AS id, fnumber AS code FROM public.t_iscb_data_copy "
                          "WHERE fnumber = %s AND fsource_schema = %s AND ftarget_schema = %s LIMIT 2",
                          (args.plan, mapping["source"]["id"], mapping["target"]["id"]))
            mapping["plan"] = unique("数据集成方案不存在或源、目标对象与规则不匹配")
            if args.trigger_on_miss:
                query.execute("SELECT fid::text AS id, fnumber AS code FROM public.t_isc_data_copy_trigger "
                              "WHERE fnumber = %s AND fdata_copy = %s LIMIT 2",
                              (args.trigger_on_miss, mapping["plan"]["id"]))
                mapping["trigger"] = unique("启动方案与指定数据集成方案不匹配")
    return mapping


def verify_mapping(row, mapping):
    expected = {"source_object": mapping["source"]["id"], "target_object": mapping["target"]["id"]}
    for field in ("plan", "trigger"):
        if field in mapping:
            expected[field] = mapping[field]["id"]
    if mapping["type"] is not None:
        expected["mapping_type"] = mapping["type"]
    if any(row[key] != value for key, value in expected.items()):
        raise ValueError("值转换规则的集成对象或方案回读不匹配")
    if "fuzzy" in mapping and (row["fuzzy"] == "1") != mapping["fuzzy"]:
        raise ValueError("值转换规则的模糊匹配开关回读不匹配")
    if "plan" in mapping and (row["run_on_miss"] == "1") != ("trigger" in mapping):
        raise ValueError("候选键映射的未命中启动设置回读不匹配")


def cache_entry(rule_id, source):
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fid::text AS id, ftar AS output FROM public.t_iscb_value_conv_cache "
                      "WHERE fconvert_rule = %s AND fsrc = %s LIMIT 2", (rule_id, source))
        rows = query.fetchall()
    if len(rows) > 1:
        raise ValueError("指定规则和源值存在多条缓存")
    return dict(rows[0]) if rows else None


def run_cache(args, rule_id):
    cached = cache_entry(rule_id, args.input)
    delete = args.mode == "cache-delete"
    if delete and not cached:
        raise ValueError("没有找到要删除的缓存")
    invoke("value-rule-cache", args.timeout, context={"id": rule_id, "code": args.code, "source": args.input,
           "cacheEntry": cached, "delete": delete})
    if delete and cache_entry(rule_id, args.input) is not None:
        raise ValueError("原生操作后缓存记录仍存在")
    print(json.dumps({"step": "value-rule-cache-readback", "code": args.code, "deleted": delete,
                      "cached": bool(cached) and not delete}, ensure_ascii=False))
    return 0
