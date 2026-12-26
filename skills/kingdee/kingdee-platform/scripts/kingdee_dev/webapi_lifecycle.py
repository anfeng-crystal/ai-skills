"""Read a DEV WebAPI registration and copy it through the native operation."""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from database import route_database, cursor
from runner import export_integration_resource, invoke
from webapi_transfer import parse_webapi_dts


ENTITY = "isc_apic_webapi"
IDENTITY = {"$id", "$pk", "id"}
COPY_FIELDS = IDENTITY | {"number", "name", "masterid", "createtime", "modifytime", "status", "enable",
                          "not_publish", "is_publish"}
PARAMETER_ENTRIES = ("web_url_params", "web_req_header", "web_req_body", "web_resp_body", "assert_entryentity")
ENTRIES = (*PARAMETER_ENTRIES, "resources")


def add_webapi_copy_command(modes):
    copy = modes.add_parser("copy", help="原生复制 DEV WebAPI，副本保持停用且不发布")
    copy.add_argument("source", help="源登记编码")
    copy.add_argument("code", help="副本的唯一编码")
    copy.add_argument("--name", help="副本名称，省略时沿用源名称")
    copy.add_argument("--path", help="副本请求路径，省略时沿用源路径")
    copy.add_argument("--timeout", type=int, default=65)
    copy.set_defaults(handler=copy_webapi, verify_timeout=0)


def webapi_record(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT w.fid::text AS id, w.fnumber AS code, l.fname AS name, w.fenable AS enabled,
                   trim(w.fmethod) AS method, trim(w.furl_prefix) AS url_prefix, trim(w.furl_path) AS url_path,
                   w.ftimeout AS timeout, trim(w.fcharset) AS charset, trim(w.fnamespace) AS namespace,
                   trim(w.fwsinputparam) AS wsinputparam, trim(w.fwsoutputparam) AS wsoutputparam,
                   trim(w.fopenapi_version) AS openapi_version, trim(w.fin_digest) AS in_digest,
                   trim(w.fout_digest) AS out_digest, w.fscript_mode = '1' AS script_mode,
                   w.fomit_empty_params = '1' AS omit_empty_params, w.fneed_format_result = '1' AS need_format_result,
                   w.frecord_log = '1' AS record_log, w.fauth_required = '1' AS auth_required,
                   w.fnot_publish = '1' AS not_publish, w.fis_multipart = '1' AS is_multipart, c.fnumber AS connection,
                   d.fnumber AS source
            FROM public.t_iscb_apic_webapi w
            LEFT JOIN public.t_iscb_apic_webapi_l l ON l.fid = w.fid AND l.flocaleid = 'zh_CN'
            LEFT JOIN public.t_iscb_connection_type c ON c.fid = w.fconn_type
            LEFT JOIN public.t_isc_datasource d ON d.fid = w.fgroupid
            WHERE w.fnumber = %s LIMIT 2
        """, (code,))
        rows = [dict(row) for row in query]
    if len(rows) > 1:
        raise ValueError("DEV WebAPI 登记编码没有唯一匹配")
    return rows[0] if rows else None


def copy_definition(package):
    result = {key: value for key, value in package.items() if key not in COPY_FIELDS}
    for section in ENTRIES:
        rows = package.get(section)
        if rows is None:
            continue
        indexes = {row["id"]: index for index, row in enumerate(rows) if "id" in row}
        result[section] = [
            {key: indexes.get(value, value) if key == "pid" else value for key, value in row.items() if key not in IDENTITY}
            for row in rows
        ]
    return result


def export_definition(record, path, timeout):
    export_integration_resource(path, timeout, ENTITY, record["id"], record["code"], discard_after_verify=True)
    return parse_webapi_dts(path.read_bytes(), record["code"])


def copy_webapi(args):
    if args.source == args.code or any(not re.fullmatch(r"[\w.-]{1,80}", code) for code in (args.source, args.code)):
        raise ValueError("请填写两个不同的有效 WebAPI 编码")
    if args.name is not None and not args.name.strip():
        raise ValueError("副本名称不能为空")
    if args.path is not None:
        path = urlsplit(args.path)
        if (not args.path.startswith("/") or args.path.startswith("//") or path.path != args.path
                or any(character.isspace() for character in args.path)):
            raise ValueError("副本路径须以 / 开头，且只包含路径部分")
    source = webapi_record(args.source)
    if not source:
        raise ValueError("DEV 没有指定的源 WebAPI 登记")
    name = args.name if args.name is not None else source["name"]
    if not name or not name.strip():
        raise ValueError("源登记没有可沿用的名称，请指定 --name")
    if webapi_record(args.code):
        raise ValueError("DEV 已有该副本编码，复制未提交")
    with TemporaryDirectory(prefix="kingdee-webapi-copy-") as directory:
        src = export_definition(source, Path(directory, "source.dts"), args.timeout)
        translations = src.get("name") if isinstance(src.get("name"), dict) else {}
        invoke("webapi-copy", args.timeout, context={"id": source["id"], "code": source["code"],
               "target": {"code": args.code, "name": name, "path": args.path, "translations": translations}})
        copied = webapi_record(args.code)
        if not copied or copied["id"] == source["id"] or copied["name"] != name:
            raise ValueError("DEV 未回读到具有独立内码及指定名称的 WebAPI 副本")
        dst = export_definition(copied, Path(directory, "copy.dts"), args.timeout)
    if dst.get("name") != {**translations, "zh_CN": name}:
        raise ValueError("DEV 副本的名称和语言版本与预期不一致")
    expected = copy_definition(src)
    if args.path is not None:
        expected["url_path"] = args.path
        if src.get("script_mode") is False and isinstance(src.get("invoke_script_tag"), str):
            old_url = "#{$website}" + (src.get("url_path") or "")
            expected["invoke_script_tag"] = src["invoke_script_tag"].replace(old_url, "#{$website}" + args.path, 1)
    actual = copy_definition(dst)
    different = sorted(key for key in expected.keys() | actual.keys()
                       if key not in expected or key not in actual or expected[key] != actual[key])
    if different:
        raise ValueError("DEV 副本配置与源登记不一致 " + "、".join(different))
    for section in PARAMETER_ENTRIES:
        source_ids = {row["id"] for row in src.get(section, [])}
        copied_ids = {row["id"] for row in dst.get(section, [])}
        if source_ids & copied_ids:
            raise ValueError("DEV 副本分录仍使用源内码 " + section)
    if dst.get("enable") != "0" or dst.get("not_publish") is not True or dst.get("is_publish") is not False:
        raise ValueError("DEV 原生 DTS 未确认副本停用且不发布")
    if webapi_record(args.source) != source:
        raise ValueError("复制期间源 WebAPI 登记回读发生变化，请核对")
    print(json.dumps({"step": "webapi-copied", "source": args.source, "sourceId": source["id"],
                      "code": args.code, "id": copied["id"], "name": copied["name"],
                      "entryCounts": {key: len(dst.get(key, [])) for key in ENTRIES}}, ensure_ascii=False))
    return 0
