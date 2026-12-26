"""Persist and exercise WebAPI registrations through the DEV interface."""
import hashlib
import json
from pathlib import Path
import re
import shlex
from urllib.parse import urlsplit

from database import route_database, cursor
from runner import export_integration_resource, invoke
from webapi_ai import add_webapi_ai_command, import_webapi_by_ai
from webapi_category import add_webapi_category_commands
from webapi_history import add_api_history_commands, compare_webapi_history, restore_webapi_history, webapi_history
from webapi_lifecycle import add_webapi_copy_command, webapi_record
from webapi_transfer import MAX_BYTES, add_webapi_transfer_options, export_registered_api_zip, webapi_import_dts, webapi_import_results


TEXT = {"charset", "in_digest", "out_digest", "namespace", "wsinputparam", "wsoutputparam", "openapi_version"}
SWITCHES = {"omit_empty_params", "script_mode", "need_format_result", "record_log", "auth_required",
            "not_publish", "is_multipart"}
METHODS = {"GET", "POST", "HEAD", "OPTIONS", "PUT", "DELETE", "TRACE", "PATCH"}
PARAMETER_FIELDS = {"name": "name", "type": "type", "default": "value", "description": "desc", "required": "required"}
PARAMETER_TYPES = {"string", "int", "decimal", "datetime", "long", "boolean", "double", "ENUM", "STRUCT", "unknown"}
SECRET_PARAMETER = re.compile(r"authorization|cookie|password|secret|token|api[-_]?key", re.I)


def entry_schema():
    schema = {}
    for name, entry, prefix in (("query", "web_url_params", "url"), ("headers", "web_req_header", "req_h"),
                                ("body", "web_req_body", "req_b"), ("response", "web_resp_body", "resp_b")):
        fields = dict(PARAMETER_FIELDS)
        if name != "headers":
            fields["array"] = "is_array"
        if name in {"body", "response"}:
            fields["example"] = "example"
        else:
            del fields["type"]
            del fields["required"]
        schema[name] = (entry, {key: prefix + "_param_" + field for key, field in fields.items()})
    schema["assertions"] = ("assert_entryentity", {"name": "assert_name", "condition": "assert_condition",
                                                  "message": "assert_failed_content"})
    return schema


def add_webapi_command(commands):
    menu = commands.add_parser("webapi", help="配置、加载和运行 DEV WebAPI 登记")
    modes = menu.add_subparsers(dest="mode", required=True)
    add_webapi_ai_command(modes, run_webapi)
    add_webapi_category_commands(modes)
    add_webapi_copy_command(modes)
    add_api_history_commands(modes, run_webapi)
    for mode in ("create", "create-native", "update", "show", "enable", "disable", "test", "prepare-source", "logs",
                 "export", "export-zip", "import-dts", "import-results", "import-curl", "import-swagger"):
        parser = modes.add_parser(mode)
        parser.add_argument("code")
        parser.add_argument("--timeout", type=int, default=65, help="等待 DEV 界面接口的秒数")
        parser.set_defaults(verify_timeout=0, handler=run_webapi)
    for creator in ("create", "create-native"):
        modes.choices[creator].add_argument("config", type=Path, help="登记配置 JSON")
    modes.choices["update"].add_argument("config", type=Path,
                                         help="停用登记的修改 JSON，分录按名称更新或追加，仅修改提供的字段")
    modes.choices["logs"].add_argument("--limit", type=int, default=20)
    modes.choices["export"].add_argument("--output", type=Path, help="指定 .dts 保存路径，省略时校验后丢弃")
    add_webapi_transfer_options(modes)
    for mode in ("import-curl", "import-swagger"):
        importer = modes.choices[mode]
        importer.add_argument("file", type=Path, help="cURL 文本或 OpenAPI 定义文件")
        importer.add_argument("--source", required=True, help="DEV WebAPI 数据源编码")
        importer.add_argument("--name", required=True, help="新登记的名称")
        importer.add_argument("--input-mode", choices=("text", "file"), default="text",
                              help="粘贴文件文本或通过原生附件上传")
        importer.add_argument("--not-publish", action="store_true", default=None, help="开启不发布")
    swagger = modes.choices["import-swagger"]
    swagger.add_argument("--operation", help="多操作时指定完整请求地址或以 / 开头的路径")
    swagger.add_argument("--method", type=str.upper, choices=sorted(METHODS), help="按请求方式选择操作")
    swagger.add_argument("--content-type", help="填写登记的 Content-Type 请求头，例如 application/json")
    swagger.add_argument("--url", help="填写与数据源前缀一致的完整地址，覆盖解析后的请求路径")
    source = modes.choices["prepare-source"]
    source.add_argument("name")
    source.add_argument("--origin", required=True, help="WebAPI 连接的协议、主机和端口")
    test = modes.choices["test"]
    test.add_argument("--input", type=Path, help="包含 query、headers、body 的请求 JSON")
    expect = test.add_mutually_exclusive_group(required=True)
    expect.add_argument("--expect-json", type=Path, help="预期响应包含的 JSON 字段和值")
    expect.add_argument("--expect-text", help="预期响应中的字面文本")
    expect.add_argument("--expect-error", help="预期错误详情中的字面文本")


def load_json(path):
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("WebAPI JSON 文件顶层须为对象")
    return value


def setup_webapi(code, config, config_timeout, *, native=False):
    schema = entry_schema()
    unknown = set(config) - TEXT - SWITCHES - set(schema) - {"name", "url", "method", "timeout", "source"}
    if unknown:
        raise ValueError("WebAPI 登记配置包含还未支持的字段 " + ", ".join(sorted(unknown)))
    name, method, url = config.get("name"), config.get("method"), config.get("url")
    validate_name_and_method(name, method)
    endpoint = parse_webapi_url(url)
    source = resolve_webapi_source(config.get("source"))
    fields = webapi_options(config)
    if native:
        verify_source_prefix(source["code"], endpoint)
    request = {"method": method, "urlPath": endpoint.path} if native else {"curl": f"curl -X {method} {shlex.quote(url)}"}
    entries = encode_webapi_entries(schema, config)
    invoke("webapi-create-native" if native else "webapi-create", config_timeout,
           context={"code": code, "name": name, "fields": fields, "entries": entries, "source": source, **request})
    result = webapi_record(code)
    actual_url = (result["url_prefix"] or "") + (result["url_path"] or "") if result else None
    if not result or actual_url != url or result["name"] != name or result["method"] != method or result["source"] != source["code"]:
        raise ValueError("DEV 回读的名称、URL 或请求方式与登记输入不一致")
    verify_webapi_options(result, fields)
    actual_entries = read_webapi_entries(result["id"], schema)
    for key in schema.keys() & config.keys():
        rows = actual_entries[key]
        if len(rows) != len(config[key]) or any(
            any(actual[field] != value for field, value in expected.items())
            for expected, actual in zip(config[key], rows, strict=True)
        ):
            raise ValueError(f"DEV WebAPI 分录回读与请求不一致 {key}")
    return result


def import_webapi_definition(args):
    if not args.name.strip():
        raise ValueError("WebAPI 登记名称不能为空")
    source = resolve_webapi_source(args.source)
    path = args.file.absolute()
    if not path.is_file() or not 0 < path.stat().st_size <= MAX_BYTES:
        raise ValueError("请传入不超过 50 MB 的 WebAPI 定义文件")
    content = path.read_bytes()
    if not content.strip():
        raise ValueError("WebAPI 定义文件不能为空")
    context = {"code": args.code, "name": args.name, "source": source, "fields": {}, "entries": {}}
    if args.not_publish is not None:
        context["fields"]["not_publish"] = args.not_publish
    if args.input_mode == "file":
        context.update(path=str(path), sha256=hashlib.sha256(content).hexdigest())
    else:
        context["content"] = content.decode("utf-8-sig")
    if args.mode == "import-swagger":
        if args.operation and not args.operation.startswith("/"):
            parse_webapi_url(args.operation)
        if args.content_type is not None and not args.content_type.strip():
            raise ValueError("Content-Type 请求头不能为空")
        context.update(operation=args.operation, method=args.method, contentType=args.content_type)
        if args.url is not None:
            endpoint = parse_webapi_url(args.url)
            verify_source_prefix(args.source, endpoint)
            context["fields"].update(url_prefix=f"{endpoint.scheme}://{endpoint.netloc}", url_path=endpoint.path)
    invoke("webapi-" + args.mode, args.timeout, context=context)
    result = webapi_record(args.code)
    if not result or result["name"] != args.name or result["source"] != source["code"]:
        raise ValueError("DEV 未回读到原生导入登记的名称和数据源")
    verify_webapi_options(result, context["fields"])
    if context.get("contentType"):
        headers = read_webapi_entries(result["id"], entry_schema())["headers"]
        actual = [row["default"] for row in headers if row["name"].casefold() == "content-type"]
        if actual != [context["contentType"]]:
            raise ValueError("DEV 未回读到指定的 Content-Type 请求头")
    return result


def validate_name_and_method(name, method):
    if not isinstance(name, str) or not name.strip() or not isinstance(method, str) or method not in METHODS:
        raise ValueError("请填写名称和 DEV 界面支持的请求方式")


def parse_webapi_url(url):
    if not isinstance(url, str) or any(character.isspace() for character in url):
        raise ValueError("URL 须填写完整且无空白字符")
    endpoint = urlsplit(url)
    if endpoint.scheme not in {"http", "https"} or not endpoint.hostname or endpoint.username or endpoint.password or endpoint.fragment:
        raise ValueError("URL 须是无账号或片段的 HTTP 或 HTTPS 地址")
    if endpoint.query:
        raise ValueError("请用独立的 Query 分录登记查询参数")
    return endpoint


def resolve_webapi_source(source):
    if not isinstance(source, str) or not source.strip():
        raise ValueError("请填写 DEV WebAPI 数据源编码")
    with cursor(route_database("eip")) as query:
        query.execute("SELECT fid::text AS id FROM public.t_isc_datasource WHERE fnumber = %s LIMIT 2", (source,))
        sources = query.fetchall()
    if len(sources) != 1:
        raise ValueError("DEV 数据源没有唯一匹配")
    return {"id": sources[0]["id"], "code": source}


def verify_source_prefix(source, endpoint):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT trim(l.fhttp_protocal) AS scheme, trim(l.fserver_ip) AS host, trim(l.fserver_port) AS port
            FROM public.t_isc_datasource d JOIN public.t_isc_database_link l ON l.fid = d.fdblink
            WHERE d.fnumber = %s AND trim(l.fdatabase_type) = 'WebAPI'
        """, (source,))
        connection = query.fetchone()
    default_port = 443 if endpoint.scheme == "https" else 80
    if (not connection or endpoint.scheme != connection["scheme"] or endpoint.hostname != (connection["host"] or "").lower() or
            str(endpoint.port or default_port) != (connection["port"] or str(default_port))):
        raise ValueError("DEV URL 前缀由数据源确定，所填地址前缀与所选数据源不一致")


def webapi_options(config):
    fields = {key: value for key, value in config.items() if key in TEXT | SWITCHES | {"timeout"}}
    for key, value in fields.items():
        if key in TEXT and not isinstance(value, str) or key in SWITCHES and type(value) is not bool:
            raise ValueError(f"WebAPI 参数类型错误 {key}")
        if key == "timeout" and (type(value) is not int or value <= 0):
            raise ValueError("WebAPI 请求超时须为正整数")
    return fields


def verify_webapi_options(result, fields):
    if any(result[key] != value for key, value in fields.items()):
        raise ValueError("DEV 回读的 WebAPI 选项与登记输入不一致")


def update_webapi(record, config, timeout):
    if record["enabled"] != "0":
        raise ValueError("请先停用该 DEV WebAPI 再修改")
    schema = entry_schema()
    supported = TEXT | SWITCHES | schema.keys() | {"name", "method", "url", "url_prefix", "url_path", "timeout", "source"}
    if not config or set(config) - supported:
        raise ValueError("请至少提供一个支持修改的 WebAPI 基本信息或选项")
    validate_name_and_method(config.get("name", record["name"]), config.get("method", record["method"]))
    fields = webapi_options(config) | {key: config[key] for key in ("name", "method") if key in config}
    url_parts = {"url_prefix", "url_path"}
    if "url" in config:
        if config.keys() & url_parts:
            raise ValueError("完整 URL 与独立 URL 前缀、路径不可同时使用")
        endpoint = parse_webapi_url(config["url"])
        fields.update(url_prefix=f"{endpoint.scheme}://{endpoint.netloc}", url_path=endpoint.path)
    elif config.keys() & url_parts:
        prefix = config.get("url_prefix", record["url_prefix"])
        path = config.get("url_path", record["url_path"])
        if not isinstance(prefix, str) or not isinstance(path, str) or path and not path.startswith("/"):
            raise ValueError("请填写 URL 前缀和以 / 开头的路径")
        parse_webapi_url(prefix + path)
        fields.update({key: config[key] for key in url_parts & config.keys()})
    source = resolve_webapi_source(config["source"]) if "source" in config else None
    changed_source = source if source and source["code"] != record["source"] else None
    if "url_prefix" in fields:
        if changed_source:
            verify_source_prefix(changed_source["code"], parse_webapi_url(fields["url_prefix"]))
        elif fields["url_prefix"] != record["url_prefix"]:
            raise ValueError("DEV URL 前缀由数据源确定，请填写原数据源的前缀或指定匹配的数据源")
    before = read_webapi_entries(record["id"], schema)
    edits, expected_entries = prepare_webapi_entry_updates(schema, config, before)
    validate_webapi_content_type(config.get("method", record["method"]), expected_entries["headers"])
    if not fields and not changed_source and not edits:
        return record
    invoke("webapi-update", timeout, context={"code": record["code"], "id": record["id"],
                                               "fields": fields, "source": changed_source, "entryUpdates": edits})
    result = webapi_record(record["code"])
    if not result or result["id"] != record["id"] or result["enabled"] != "0":
        raise ValueError("DEV 修改后未回读到原 WebAPI 登记及停用状态")
    if source and result["source"] != source["code"]:
        raise ValueError("DEV WebAPI 数据源修改回读不一致")
    verify_webapi_options(result, fields)
    after = read_webapi_entries(result["id"], schema)
    for section, rows in expected_entries.items():
        if len(rows) != len(after[section]) or any(
            any(actual[key] != value for key, value in wanted.items())
            for wanted, actual in zip(rows, after[section], strict=True)
        ):
            raise ValueError(f"DEV WebAPI 修改后分录回读不一致 {section}")
    return result


def prepare_webapi_entry_updates(schema, config, current):
    encoded = encode_webapi_entries(schema, config)
    edits = []
    expected = {section: [dict(row) for row in rows] for section, rows in current.items()}
    for section, (grid, fields) in schema.items():
        if not encoded.get(grid):
            continue
        rows = expected[section]
        seen = set()
        for supplied, values in zip(config[section], encoded[grid], strict=True):
            name = supplied["name"]
            compare = str.casefold if section == "headers" else str
            key = compare(name)
            if key in seen:
                raise ValueError(f"WebAPI 更新重复指定分录名称 {section}")
            seen.add(key)
            matches = [index for index, row in enumerate(rows) if compare(row["name"]) == key]
            if len(matches) > 1:
                raise ValueError(f"DEV WebAPI 分录名称不唯一 {section}")
            if matches:
                index = matches[0]
                previous = rows[index]["name"]
                rows[index].update(supplied)
            else:
                index, previous = len(rows), None
                rows.append(dict(supplied))
            edits.append({"grid": grid, "nameField": fields["name"], "row": index,
                          "previousName": previous, "values": values})
    return edits, expected


def validate_webapi_content_type(method, headers):
    if method != "POST":
        return
    content_type = next((row.get("default") or "" for row in headers if row["name"].casefold() == "content-type"), "")
    if content_type.startswith("$") or not any(
        token in content_type for token in ("json", "xml", "x-www-form-urlencoded", "multipart/form-data")
    ):
        raise ValueError("POST 请求须配置平台支持的常量 Content-Type 请求头")


def encode_webapi_entries(schema, config):
    result = {}
    for key, (entry, fields) in schema.items():
        if key not in config:
            continue
        rows = config[key]
        if not isinstance(rows, list):
            raise ValueError(f"WebAPI 分录须使用数组 {key}")
        encoded = []
        for row in rows:
            if not isinstance(row, dict) or set(row) - set(fields) or not str(row.get("name", "")).strip():
                raise ValueError(f"WebAPI 分录须提供名称和支持的参数 {key}")
            if any(type(value) is not (bool if field in {"array", "required"} else str) for field, value in row.items()):
                raise ValueError(f"WebAPI 分录字段类型错误 {key}")
            if "type" in row and row["type"] not in PARAMETER_TYPES and (key, row["type"]) != ("body", "IERP_FILE"):
                raise ValueError(f"WebAPI 分录参数类型无效 {key}")
            encoded.append({fields[field]: value for field, value in row.items()})
        result[entry] = encoded
    return result


def read_webapi_entries(record_id, schema):
    result = {}
    with cursor(route_database("eip")) as query:
        for key, (entry, fields) in schema.items():
            # Entry and column names are derived only from the static form schema.
            columns = []
            for field, column in fields.items():
                value = f"f{column} = '1'" if field in {"array", "required"} else f"trim(f{column})"
                columns.append(f'{value} AS "{field}"')
            query.execute(f"SELECT {', '.join(columns)} FROM public.t_iscb_{entry} WHERE fid = %s ORDER BY fseq", (record_id,))
            result[key] = [dict(row) for row in query if row["name"]]
    return result


def read_integration_api_logs(record_id, limit):
    if not 1 <= limit <= 100:
        raise ValueError("日志条数须在 1 至 100 之间")
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, trim(fstate) AS state, fstart_time::text AS started, fend_time::text AS ended,
                   substring(fresult_tag from 'traceId:([0-9a-fA-F]{8,32})') AS trace_id
            FROM public.t_iscb_apic_log WHERE fapi_ref = %s ORDER BY fstart_time DESC LIMIT %s
        """, (record_id, limit))
        return [dict(row) for row in query]


def webapi_logs(record, limit):
    rows = read_integration_api_logs(record["id"], limit)
    print(json.dumps({"step": "webapi-execution-logs", "code": record["code"], "logs": rows}, ensure_ascii=False))
    return 0


def run_webapi(args):
    if not re.fullmatch(r"[\w.-]{1,80}", args.code):
        raise ValueError("WebAPI 编码无效")
    if args.mode == "prepare-source":
        return prepare_source(args)
    if args.mode == "import-ai":
        return import_webapi_by_ai(args, resolve_webapi_source)
    if args.mode == "import-dts":
        return webapi_import_dts(args, webapi_record)
    if args.mode == "import-results":
        return webapi_import_results(args)
    record = webapi_record(args.code)
    if args.mode in {"create", "create-native", "import-curl", "import-swagger"}:
        if record:
            raise ValueError("该 WebAPI 编码已存在，请先回读")
        record = (setup_webapi(args.code, load_json(args.config), args.timeout, native=args.mode == "create-native")
                  if args.mode in {"create", "create-native"} else import_webapi_definition(args))
    if not record:
        raise ValueError("DEV 没有该 WebAPI 登记")
    if args.mode.startswith("history"):
        return {"history": webapi_history, "history-compare": compare_webapi_history,
                "history-restore": restore_webapi_history}[args.mode](args, record)
    if args.mode == "export":
        return export_integration_resource(args.output, args.timeout, "isc_apic_webapi", record["id"], record["code"])
    if args.mode == "export-zip":
        return export_registered_api_zip(args, record)
    if args.mode == "update":
        record = update_webapi(record, load_json(args.config), args.timeout)
    if args.mode == "logs":
        return webapi_logs(record, args.limit)
    if args.mode in {"enable", "disable"}:
        desired = "1" if args.mode == "enable" else "0"
        if record["enabled"] != desired:
            invoke("webapi-status", args.timeout, context={"code": args.code, "id": record["id"], "action": args.mode})
            record = webapi_record(args.code)
            if not record or record["enabled"] != desired:
                raise ValueError("DEV WebAPI 使用状态未确认")
    if args.mode == "test":
        if record["enabled"] != "1":
            raise ValueError("请先启用该 DEV WebAPI")
        supplied = load_json(args.input) if args.input else {}
        if set(supplied) - {"query", "headers", "body"} or any(not isinstance(v, dict) for v in supplied.values()):
            raise ValueError("WebAPI 请求文件支持 query、headers 和 body 三个对象")
        expects = load_json(args.expect_json) if args.expect_json else None
        previous = {row["id"] for row in read_integration_api_logs(record["id"], 20)} if record["record_log"] else set()
        invoke("webapi-test", args.timeout, context={"code": args.code, "id": record["id"], "input": supplied,
               "expectedJson": expects, "expectedText": args.expect_text, "expectedError": args.expect_error})
        if record["record_log"]:
            created = [row for row in read_integration_api_logs(record["id"], 20) if row["id"] not in previous]
            state = "F" if args.expect_error else "S"
            if len(created) != 1 or created[0]["state"] != state:
                raise ValueError("未回读到与本次 WebAPI 测试预期一致的唯一调用日志")
            print(json.dumps({"step": "webapi-test-log-confirmed", **created[0]}, ensure_ascii=False))
        return 0
    if args.mode in {"create", "create-native", "update", "show", "import-curl", "import-swagger"}:
        record["entries"] = read_webapi_entries(record["id"], entry_schema())
        for key in ("query", "headers", "body", "response"):
            for entry in record["entries"][key]:
                if SECRET_PARAMETER.search(entry["name"]):
                    for field in ("default", "example"):
                        if entry.get(field):
                            entry[field] = "[已隐藏]"
    print(json.dumps({"step": "webapi-readback", **record}, ensure_ascii=False))
    return 0


def connection_records(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid::text AS id, fnumber AS code, trim(fdatabase_type) AS kind, trim(fserver_ip) AS host,
                   trim(fserver_port) AS port, trim(fhttp_protocal) AS scheme
            FROM public.t_isc_database_link WHERE fnumber = %s LIMIT 2
        """, (code,))
        connections = [dict(row) for row in query]
        query.execute("SELECT fid::text AS id, fdblink::text AS link FROM public.t_isc_datasource WHERE fnumber = %s LIMIT 2",
                      (code,))
        sources = [dict(row) for row in query]
    if len(connections) > 1 or len(sources) > 1:
        raise ValueError("WebAPI 连接或数据源编码没有唯一匹配")
    return connections[0] if connections else None, sources[0] if sources else None


def prepare_source(args):
    endpoint = urlsplit(args.origin)
    if (endpoint.scheme not in {"http", "https"} or not endpoint.hostname or endpoint.username or endpoint.password
            or endpoint.path not in {"", "/"} or endpoint.query or endpoint.fragment):
        raise ValueError("连接只接收 HTTP 或 HTTPS 的协议、主机和端口")
    port = endpoint.port or (443 if endpoint.scheme == "https" else 80)
    expected = {"kind": "WebAPI", "host": endpoint.hostname, "port": str(port), "scheme": endpoint.scheme}
    connection, source = connection_records(args.code)
    if not connection and not source:
        with cursor(route_database("eip")) as query:
            query.execute("SELECT fid::text AS id FROM public.t_iscb_connection_type WHERE fnumber = 'WebAPI' LIMIT 2")
            types = query.fetchall()
        if len(types) != 1:
            raise ValueError("DEV 通用 WebAPI 连接类型没有唯一匹配")
        invoke("webapi-create-link", args.timeout, context={"code": args.code, "name": args.name,
               "host": endpoint.hostname, "port": port, "scheme": endpoint.scheme, "typeId": types[0]["id"]})
        connection, source = connection_records(args.code)
    if not connection or any(connection[key] != value for key, value in expected.items()):
        raise ValueError("DEV WebAPI 连接的类型或地址回读不一致")
    if not source:
        invoke("webapi-create-source", args.timeout, context=connection)
        _, source = connection_records(args.code)
    if not source or source["link"] != connection["id"]:
        raise ValueError("DEV WebAPI 数据源与连接关联回读不一致")
    print(json.dumps({"step": "webapi-source-readback", "code": args.code, "passed": True}, ensure_ascii=False))
    return 0
