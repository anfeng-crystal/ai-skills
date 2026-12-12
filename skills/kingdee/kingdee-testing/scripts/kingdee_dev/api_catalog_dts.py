"""Parse a single zero-code API catalog DTS. Reject executable extensions and ambiguous JSON."""
from hashlib import sha256
import json
import re


FIELDS = set("""
    apiservicetype modifytime modifier httpmethod headerentryentity respentryentity number masterid
    bizobject multilanguagetext enable apideftype stdmodifytime isvid id methodname appid_id creator
    createtime discription bodyentryentity isasync urlformat filter_entity version bizobject_id
    selectparam _Type_ appid name org_author_filter creator_id modifier_id extentity operation status
    cosmicver allowguest errorcodeentity
""".split())
RESPONSE_FIELDS = set("""
    number name status httpmethod httpmethod_title version version_title urlformat discription apideftype
    headerentryentity respentryentity errorcodeentity headerentryentity.seq headerentryentity.headername
    headerentryentity.headerdefaultvalue headerentryentity.headervalue headerentryentity.headerdes
    respentryentity.pid respentryentity.respparamname respentryentity.respobjpropname
    respentryentity.respparamtype respentryentity.respparamtype_title respentryentity.respparammust
    respentryentity.respparammust_title respentryentity.resp_level respentryentity.is_resp_custom
    respentryentity.resp_data_model respentryentity.is_resp_mul_value respentryentity.respdes
    respentryentity.respexample respentryentity.seq errorcodeentity.seq errorcodeentity.errorcode
    errorcodeentity.errorcodedesc
""".split())
TYPES = {"locale", "openapi_apilist", "bos_user", "bos_devportal_bizapp", "bos_devportal_bizcloud",
         "bos_entityobject", "headerentryentity", "respentryentity", "bodyentryentity", "filter_entity", "extentity"}


def unique_object(pairs):
    obj = dict(pairs)
    if len(pairs) != len(obj) or ("_Type_" in obj and obj["_Type_"] not in TYPES):
        raise ValueError("DTS 包含重复字段或未知资源类型")
    return obj


def invalid_constant(_):
    raise ValueError


def parse_package(package):
    header, raw = package.decode("utf-8-sig").strip().split("@ISC@", 1)
    if not header.startswith("({") or not header.endswith("})"):
        raise ValueError
    meta = json.loads(header[1:-1], object_pairs_hook=unique_object, parse_constant=invalid_constant)
    roots = []

    def single_definition(pairs):
        obj = unique_object(pairs)
        if obj.get("_Type_") == "openapi_apilist":
            roots.append(obj)
        if obj.keys() & {"plugin", "classname", "prescript", "prescript_tag", "sql", "script"}:
            raise ValueError
        return obj

    records = json.loads(raw, object_pairs_hook=single_definition, parse_constant=invalid_constant)
    if (not isinstance(records, list) or len(records) != 1 or len(roots) != 1 or roots[0] is not records[0]
            or meta.keys() - {"entityName", "entityTitle", "id", "number", "isRef"}):
        raise ValueError
    item = records[0]
    identifier = str(meta["id"])
    if (meta["isRef"] is not False or meta["entityName"] != "openapi_apilist" or meta["number"] != "queryOpenApi"
            or not re.fullmatch(r"[1-9]\d{0,18}", identifier) or int(identifier) > 2**63-1 or str(item["id"]) != identifier
            or str(item.get("masterid", identifier)) != identifier or item.keys() - FIELDS):
        raise ValueError
    required = {"_Type_": "openapi_apilist", "number": "queryOpenApi", "operation": "query",
                "apiservicetype": "0", "httpmethod": "1", "bizobject_id": "openapi_scriptapi",
                "version": "2", "status": "C", "enable": "1"}
    if (any(item.get(k) != v for k, v in required.items()) or item.get("methodname") or item.get("errorcodeentity")
            or item.get("allowguest", "0") not in ("0", False) or item.get("isasync", "0") != "0"
            or item["bizobject"]["number"] != required["bizobject_id"] or item["appid"]["number"] != "open"
            or item["bizobject"]["id"] != required["bizobject_id"] or item["appid"]["id"] != item["appid_id"]):
        raise ValueError
    route = item["urlformat"]
    match = re.fullmatch(r"/v2/([A-Za-z0-9_][A-Za-z0-9_-]{0,63})/open/openapi_scriptapi/queryOpenApi", route)
    title = item["name"]
    if isinstance(title, dict):
        title = title.get("zh_CN") or title.get("GLang")
    if not match or match[1] != item["isvid"] or not isinstance(title, str) or not title.strip():
        raise ValueError
    for entry in item.get("extentity", []):
        key = entry["ext_key"]
        if entry["_Type_"] != "extentity" or key not in {"maxsaveentrysize", "hiddenplugin", "ismulilang", "pvurlformat", "isserializedefaultvalue"}:
            raise ValueError
        if key in ("hiddenplugin", "pvurlformat") and entry.get("ext_value"):
            raise ValueError
    body, filters, responses = item["bodyentryentity"], item["filter_entity"], item["respentryentity"]
    groups = {"bodyentryentity": body, "filter_entity": filters, "respentryentity": responses,
              "headerentryentity": item.get("headerentryentity", [])}
    if any(not isinstance(rows, list) or any(row["_Type_"] != group for row in rows) for group, rows in groups.items()):
        raise ValueError
    if (not any(b["paramname"] == "name" for b in body)
            or any(b["paramname"] not in ("name", "number") or b["objpropname"] != b["paramname"] for b in body)
            or not any(f.get("filter_value") == "name" and f["filter_column"] in ("name", "number") for f in filters)
            or any(f["filter_column"] not in ("name", "number", "status", "enable")
                   or f.get("filter_value", "") not in ("name", "number", "")
                   or f["filter_compare"] not in ("LIKE", "EQUAL", "NOTEQUAL") for f in filters)):
        raise ValueError
    if any(r["respobjpropname"] not in RESPONSE_FIELDS or r["respparamname"] != r["respobjpropname"].split(".")[-1]
           for r in responses):
        raise ValueError
    if not {"name", "status", "httpmethod", "version", "urlformat"} <= {r["respobjpropname"] for r in responses}:
        raise ValueError
    return {"code": meta["number"], "name": title, "id": identifier, "route": route,
            "headers": len(groups["headerentryentity"]), "responses": len(responses), "inputs": len(body),
            "filters": len(filters), "sha256": sha256(package).hexdigest()}


def read_definition(path):
    if path.suffix.lower() != ".dts" or not path.is_file() or not 0 < path.stat().st_size <= 2 * 1024 * 1024:
        raise ValueError("unsupported_catalog_dts：请提供单个查询清单 DTS 文件")
    try:
        return parse_package(path.read_bytes())
    except (AttributeError, KeyError, RecursionError, TypeError, ValueError):
        raise ValueError("unsupported_catalog_dts：仅支持单一只读 queryOpenApi 零代码定义") from None
