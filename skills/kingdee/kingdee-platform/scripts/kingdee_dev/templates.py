"""Validate template configuration and read it back from the selected environment."""
from collections.abc import Mapping
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile

from database import route_database, cursor

FORMS = {
    "import": "bos_importtemplate",
    "export": "bos_importtemplate",
    "entry": "bos_importentry_template",
    "print": "bos_manageprinttpl",
}

SOURCES = {
    "import": ("t_bas_importtemplate", "fbizobject", "IMPT"),
    "export": ("t_bas_importtemplate", "fbizobject", "EXPT"),
    "entry": ("t_bas_importentrytemplate", "fbizobject", None),
    "print": ("t_bas_printtplinfo", "fbillformid", None),
}


def template_rows(kind, code=None, form=None, limit=10):
    from psycopg2 import sql
    table, object_column, template_type = SOURCES[kind]
    fields = ["fid", "fnumber", "fname", object_column, "fenable"]
    if template_type:
        fields += ["ftemplatetype", "fcomment", "fapplyscope", "fapplylayout", "fenablesetnull", "fhidefieldrow",
                   "fexchangenameandmark", "fsplitsubentries", "fforupdatemultilangfields", "fplugin"]
    elif kind == "entry":
        fields += ["ftemplatetype", "fmulcombo", "fstatus", "fplugins"]
    elif kind == "print":
        fields += ["fprinttplid", "fisdefault", "fcreateorg", "fctrlstrategy", "ftype"]
    filters, values = [], []
    for column, value in (("fnumber", code), (object_column, form), ("ftemplatetype", template_type)):
        if value is not None:
            filters.append(sql.SQL("{} = %s").format(sql.Identifier(column)))
            values.append(value)
    condition = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(filters) if filters else sql.SQL("")
    statement = sql.SQL("SELECT {} FROM public.{}{} ORDER BY fid DESC LIMIT %s").format(
        sql.SQL(", ").join(map(sql.Identifier, fields)), sql.Identifier(table), condition
    )
    with cursor(route_database("sys")) as query:
        query.execute(statement, (*values, limit))
        return [dict(row) for row in query.fetchall()]


def template_details(kind, code):
    rows = template_rows(kind, code, limit=2)
    if len(rows) != 1:
        raise ValueError("模板编码没有唯一匹配，请核对模板类型和编码")
    definition = rows[0]
    if kind in {"import", "export"}:
        with cursor(route_database("sys")) as query:
            query.execute("""
                SELECT ffieldkey, ffieldname, fmustinput, fisimport, fcolwidth, fimportprop, fexportprop,
                       fdescription, fexportformat, fexportformatname
                FROM public.t_bas_importtemplateentry
                WHERE fid = %s AND fisfield = '1' ORDER BY fseq, fentryid
            """, (definition["fid"],))
            definition["fields"] = [dict(row) for row in query.fetchall()]
            query.execute("""
                SELECT fcomment FROM public.t_bas_importtemplate_l WHERE fid = %s AND flocaleid = 'zh_CN'
            """, (definition["fid"],))
            comment = query.fetchone()
            if comment:
                definition["fcomment"] = comment["fcomment"]
            query.execute("""
                SELECT fbasedataid::text AS id FROM public.t_bas_imptemplateusers
                WHERE fid = %s ORDER BY fbasedataid
            """, (definition["fid"],))
            definition["users"] = [row["id"] for row in query.fetchall()]
            query.execute("""
                SELECT a.fatt_number, a.fatt_isinput, a.fatt_isimport, a.fatt_colwidth,
                       COALESCE(l.fattdescription, a.fattdescription) AS fattdescription
                FROM public.t_bas_importtemplate_att a
                LEFT JOIN public.t_bas_importtemplate_att_l l
                       ON l.fentryid = a.fentryid AND l.flocaleid = 'zh_CN'
                WHERE a.fid = %s ORDER BY a.fseq, a.fentryid
            """, (definition["fid"],))
            definition["attachment_panels"] = [dict(row) for row in query.fetchall()]
    elif kind == "entry":
        with cursor(route_database("sys")) as query:
            query.execute("""
                SELECT ffieldkey, fmustinput, fisimport, fimportprop, fdescription
                FROM public.t_bas_importentry_tree WHERE fid = %s ORDER BY fseq, fentryid
            """, (definition["fid"],))
            definition["fields"] = [dict(row) for row in query.fetchall()]
            query.execute("""
                SELECT fcomment FROM public.t_bas_importentrytemplate_l WHERE fid = %s AND flocaleid = 'zh_CN'
            """, (definition["fid"],))
            comment = query.fetchone()
            definition["fcomment"] = comment["fcomment"] if comment else ""
    if kind != "print":
        from psycopg2 import sql
        attachment = "t_entryimp_templateattach" if kind == "entry" else "t_bas_imptemplateattach"
        with cursor(route_database("sys")) as query:
            query.execute(sql.SQL("""
                SELECT trim(COALESCE(l.fname, a.fname)) AS name, a.fsize AS size FROM public.{} r
                JOIN public.t_bd_attachment a ON a.fid = r.fbasedataid
                LEFT JOIN public.t_bd_attachment_l l ON l.fid = a.fid AND l.flocaleid = 'zh_CN'
                WHERE r.fid = %s
            """).format(sql.Identifier(attachment)), (definition["fid"],))
            definition["samples"] = [dict(row) for row in query.fetchall()]
    return definition


HEADER_FIELDS = {
    "comment": "fcomment", "applyscope": "fapplyscope", "applylayout": "fapplylayout",
    "enablesetnull": "fenablesetnull", "hidefieldrow": "fhidefieldrow",
    "exchangenameandmark": "fexchangenameandmark", "splitsubentries": "fsplitsubentries",
    "forupdatemultilangfields": "fforupdatemultilangfields",
}
FIELD_FIELDS = {
    "ismustinput": "fmustinput", "isimport": "fisimport", "colwidth": "fcolwidth",
    "importprop": "fimportprop", "exportprop": "fexportprop", "entitydescription": "fdescription",
    "exportformat": "fexportformat", "exportformatname": "fexportformatname",
}
ATTACHMENT_FIELDS = {
    "att_isinput": "fatt_isinput", "att_isimport": "fatt_isimport",
    "att_colwidth": "fatt_colwidth", "att_description": "fattdescription",
}


def resolve_users(numbers):
    if not isinstance(numbers, list) or not numbers or not all(
            isinstance(item, str) and item.strip() for item in numbers) or len(set(numbers)) != len(numbers):
        raise ValueError("users 须为互不重复的 DEV 使用人编码")
    with cursor(route_database("sys")) as query:
        query.execute("""
            SELECT fnumber, fid::text AS id FROM public.t_sec_user
            WHERE fnumber = ANY(%s) AND fenable = '1'
        """, (numbers,))
        rows = query.fetchall()
    if len(rows) != len(numbers) or {row["fnumber"] for row in rows} != set(numbers):
        raise ValueError("指定使用人编码在 DEV 中没有唯一启用的匹配")
    return [{"number": row["fnumber"], "id": row["id"]} for row in rows]


def sample_context(value, config_dir):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("sample_xlsx 须提供示例工作簿路径")
    file = (config_dir / value).resolve()
    if file.suffix.lower() != ".xlsx" or not file.is_file() or file.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("示例模板须为本地 XLSX，且不超过 50 MB")
    with ZipFile(file) as book:
        if "xl/workbook.xml" not in book.namelist():
            raise ValueError("示例模板不是有效的 XLSX 工作簿")
    data = file.read_bytes()
    return {"path": str(file), "name": file.name, "size": len(data), "sha256": sha256(data).hexdigest()}


def configure_context(config, update=False, config_dir=Path.cwd()):
    kind, code, name, bill = (config.get(key) for key in ("kind", "code", "name", "bill"))
    if kind not in {"import", "export", "entry"} or not isinstance(code, str) or not re.fullmatch(r"[\w.-]{1,100}", code):
        raise ValueError("配置须包含模板类型 import/export/entry 和合法的唯一编码")
    if not isinstance(name, str) or not name.strip() or not isinstance(bill, str) or not re.fullmatch(r"[\w]+", bill):
        raise ValueError("配置须包含模板名称和业务对象")
    if set(config) - {"kind", "code", "name", "bill", "options", "fields", "entries",
                      "users", "plugins", "attachment_panels", "sample_xlsx"}:
        raise ValueError("模板配置含有尚未支持的参数")
    entries = config.get("entries", [])
    if kind == "entry":
        if not isinstance(entries, list) or not entries or not all(
                isinstance(key, str) and re.fullmatch(r"[\w]+", key) for key in entries):
            raise ValueError("单据体导入模板须提供原生单据体标识 entries")
    elif entries:
        raise ValueError("entries 只适用于单据体导入模板")
    options = config.get("options", {})
    header_keys = set(HEADER_FIELDS) if kind != "entry" else {"comment"}
    if not isinstance(options, Mapping) or set(options) - header_keys:
        raise ValueError("模板参数含有未核实的原生字段")
    if "applyscope" in options and options["applyscope"] not in {"0", "1"}:
        raise ValueError("applyscope 支持 0（全局共用）和 1（指定使用人）")
    if "users" in config and (kind == "entry" or options.get("applyscope") != "1"):
        raise ValueError("users 仅适用于指定使用人的导入或导出模板")
    if options.get("applyscope") == "1" and ("users" not in config and not update):
        raise ValueError("新建指定使用人的模板须提供 users")
    users = resolve_users(config["users"]) if "users" in config else None
    plugins = config.get("plugins")
    if "plugins" in config and (not isinstance(plugins, list) or
                                not all(isinstance(plugin, Mapping) for plugin in plugins)):
        raise ValueError("plugins 须为平台插件配置对象的数组")
    if plugins is not None and len(json.dumps(plugins, ensure_ascii=False)) > 2000:
        raise ValueError("插件配置超过平台字段的 2000 字符限制")
    panels = config.get("attachment_panels", {})
    if not isinstance(panels, Mapping) or (panels and kind != "import"):
        raise ValueError("attachment_panels 仅适用于导入模板")
    if any(not isinstance(edits, Mapping) or not edits or set(edits) - set(ATTACHMENT_FIELDS)
           for edits in panels.values()):
        raise ValueError("附件面板参数包含未知属性")
    sample = sample_context(config["sample_xlsx"], config_dir) if "sample_xlsx" in config else None
    if sample and kind == "export":
        raise ValueError("导出模板没有示例模板上传栏")
    fields = config.get("fields", {})
    if not isinstance(fields, Mapping) or (not fields and not update):
        raise ValueError("新建模板须包含至少一项模板字段属性")
    entry_keys = set(FIELD_FIELDS) - {"colwidth", "exportprop", "entitydescription", "exportformat",
                                     "exportformatname"} if kind == "entry" else set(FIELD_FIELDS)
    for key, edits in fields.items():
        if not isinstance(edits, Mapping) or not edits or set(edits) - entry_keys:
            raise ValueError(f"模板字段 {key} 含有未核实的属性")
    existing = template_rows(kind, code, limit=2)
    if existing and not update:
        raise ValueError("模板编码已经存在，更新现有配置请显式指定 --update")
    if update and (len(existing) != 1 or existing[0]["fbizobject"] != bill):
        raise ValueError("待更新模板必须与 DEV 中唯一模板的类型和业务对象一致")
    if update and kind == "entry" and (existing[0]["fmulcombo"] or "").strip(",").split(",") != entries:
        raise ValueError("更新单据体模板时须传入其现有单据体")
    if update and options.get("applyscope") == "1" and users is None:
        if not template_details(kind, code)["users"]:
            raise ValueError("将模板改为指定使用人时须提供 users")
    if update and sample and template_details(kind, code)["samples"]:
        raise ValueError("模板已有示例文件。请先用平台移除现有文件")
    return {
        "kind": kind, "form": FORMS[kind], "bill": bill, "entries": entries, "header": {
            "number": code, "name": {"zh_CN": name, "zh_TW": name}, **options,
        },
        "id": str(existing[0]["fid"]) if update else None,
        "fields": [{"field": key, "edits": edits} for key, edits in fields.items()],
        "users": users,
        "plugins": plugins,
        "panels": [{"field": key, "edits": edits} for key, edits in panels.items()],
        "sample": sample,
    }


def template_matches(context, actual):
    def same(expected, value):
        if isinstance(expected, bool):
            return value in (True, 1, "1") if expected else value in (False, 0, "0")
        return expected == value or expected in ("", None) and (value is None or value == "" or value == " ")

    header = context["header"]
    if (actual["fnumber"] != header["number"] or actual["fname"] != header["name"]["zh_CN"]
            or actual["fbizobject"] != context["bill"]):
        return False
    if not all(same(header[key], actual.get(column)) for key, column in HEADER_FIELDS.items() if key in header):
        return False
    if context["users"] is not None and sorted(user["id"] for user in context["users"]) != sorted(actual.get("users", [])):
        return False
    if context["plugins"] is not None:
        stored = actual["fplugins"] if context["kind"] == "entry" else actual["fplugin"]
        if json.loads((stored or "").strip() or "[]") != context["plugins"]:
            return False
    if context["sample"] and not any(
            row["name"] == context["sample"]["name"] and int(row["size"]) == context["sample"]["size"]
            for row in actual["samples"]):
        return False
    if context["kind"] == "entry" and set((actual["fmulcombo"] or "").strip(",").split(",")) != set(context["entries"]):
        return False
    panels = {row["fatt_number"]: row for row in actual.get("attachment_panels", [])}
    if not all(row["field"] in panels and all(
            same(value, panels[row["field"]].get(ATTACHMENT_FIELDS[key])) for key, value in row["edits"].items()
    ) for row in context["panels"]):
        return False
    details = {field["ffieldkey"]: field for field in actual["fields"]}
    return all(row["field"] in details and all(
        same(value, details[row["field"]].get(FIELD_FIELDS[key])) for key, value in row["edits"].items()
    ) for row in context["fields"])
