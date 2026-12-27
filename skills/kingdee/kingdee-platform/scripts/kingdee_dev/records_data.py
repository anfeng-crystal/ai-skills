"""Resolve persisted scalar fields, then read only the named business object and keys."""
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import json
import re
from xml.etree import ElementTree

from database import cursor, route_database, runtime_entity
from operation_routes import read_operation_routes

TEXT = {"TextProp", "MuliLangTextProp", "ComboProp", "VarcharProp", "TextAreaProp"}
INTEGERS = {"IntegerProp", "BigIntProp", "LongProp"}
DECIMALS = {"DecimalProp", "AmountProp", "QtyProp", "PriceProp"}
EDITABLE_REFERENCES = {"BasedataProp", "UserProp", "RefBillProp"}
TYPES = TEXT | INTEGERS | DECIMALS | EDITABLE_REFERENCES | {"DateProp", "BooleanProp", "MainOrgProp", "BillStatusProp"}


def reference_entity(prop):
    if prop["_Type_"] == "UserProp":
        return "bos_user"
    key = "BillEntityId" if prop["_Type_"] == "RefBillProp" else "BaseEntityId"
    if not prop.get(key):
        raise ValueError(f'{prop["Name"]} 缺少引用对象 {key}')
    return prop[key]


def positive_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", value) or int(value) >= 2**63:
        raise ValueError("内码须为正整数的十进制字符串")
    return value


def checked_number(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or "\0" in value:
        raise ValueError("编码须为非空文本且首尾不含空白")
    return value


def check_value(prop, value):
    """Preserve input types. The form API must never receive a rounded integer."""
    key, kind = prop["Name"], prop["_Type_"]
    if kind in INTEGERS:
        bits = 32 if kind == "IntegerProp" else 64
        if type(value) is not int or not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
            raise ValueError(f"{key} 须为 {bits} 位范围内的 JSON 整数，不接受小数、字符串或布尔值")
    elif kind in DECIMALS:
        if type(value) not in (Decimal, int):
            raise ValueError(f"{key} 须为 JSON 数值")
        value = Decimal(value)
        precision, scale = int(prop.get("Precision", 28)), int(prop.get("Scale", 0))
        if (not value.is_finite() or -value.as_tuple().exponent > scale or
                value.adjusted() >= precision - scale and not value.is_zero()):
            raise ValueError(f"{key} 超出运行期精度或小数位数")
    elif kind == "DateProp":
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError(f"{key} 日期请用 YYYY-MM-DD")
        date.fromisoformat(value)
    elif kind in EDITABLE_REFERENCES | {"MainOrgProp"}:
        if not isinstance(value, dict) or set(value) != {"id", "number"}:
            raise ValueError(f"{key} 引用须同时给出 id 和 number")
        positive_id(value["id"])
        checked_number(value["number"])
    elif kind == "BooleanProp":
        if type(value) is not bool:
            raise ValueError(f"{key} 须为 JSON 布尔值")
    elif kind in TEXT | {"BillStatusProp"}:
        if (not isinstance(value, str) or "\0" in value or len(value) > int(prop.get("MaxLenth", 65535))
                or prop.get("MustInput") and not value.strip()):
            raise ValueError(f"{key} 文本类型、长度或必填校验失败")
    else:
        raise ValueError(f"未支持的字段类型 {kind}")
    return value


def persisted(value):
    return value["id"] if isinstance(value, dict) else value


def normalize(prop, value):
    if value is None:
        return None
    kind = prop["_Type_"]
    if kind == "DateProp" and isinstance(value, (date, datetime)):
        return value.isoformat()[:10]
    if kind in EDITABLE_REFERENCES | {"MainOrgProp"}:
        return str(value)
    if kind == "BooleanProp":
        return {"1": True, "0": False}.get(value, value)
    return value


def column_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
        raise ValueError("元数据没有可核对的物理表或列")
    return name.lower()


@dataclass
class Table:
    name: str
    fields: dict
    locale: str = ""

    def prop(self, key, *, edit=False):
        prop = self.fields.get(key)
        if not prop or edit and (prop.get("Sys") or prop["_Type_"] in {"BillStatusProp", "MainOrgProp"}):
            raise ValueError(f"{key} 未映射到支持的{'可编辑' if edit else '持久化'}字段")
        return prop

    def select(self, query, keys, filters, *, entry=False):
        from psycopg2 import sql

        def expression(key):
            if key == "id":
                return sql.SQL("m.fid")
            prop = self.prop(key)
            col = sql.Identifier("l" if prop.get("locale") else "m", prop["Alias"])
            if prop["_Type_"] == "DateProp":
                return sql.SQL("{}::date").format(col)
            return col

        if not filters:
            raise ValueError("缺少业务记录定位条件")
        key_list = sorted(set(keys))
        cols = [sql.SQL("m.fentryid::text AS id, m.fseq AS seq" if entry else "m.fid::text AS id"),
                sql.SQL("m.xmin::text AS revision")]
        cols += [sql.SQL("{} AS {}").format(expression(k), sql.Identifier(k)) for k in key_list]
        join = sql.SQL("")
        if any(self.prop(k).get("locale") for k in set(key_list) | (set(filters) - {"id"})):
            join = sql.SQL(" LEFT JOIN public.{} l ON l.fid=m.fid AND l.flocaleid='zh_CN'").format(
                sql.Identifier(self.locale))
        conditions = [sql.SQL("{} = %s").format(expression(k)) for k in filters]
        statement = sql.SQL("SELECT {} FROM public.{} m{} WHERE {} {}").format(
            sql.SQL(", ").join(cols), sql.Identifier(self.name), join, sql.SQL(" AND ").join(conditions),
            sql.SQL("ORDER BY m.fseq,m.fentryid LIMIT 501" if entry else "LIMIT 2"))
        query.execute(statement, tuple(persisted(v) for v in filters.values()))
        result = []
        for row in query.fetchall():
            values = {k: normalize(self.prop(k), row[k]) for k in key_list}
            result.append({"id": row["id"], "fields": values, "revision": row["revision"],
                           **({"seq": row["seq"]} if entry else {})})
        if entry and len(result) > 500:
            raise ValueError("单张单据的分录回读超过 500 行")
        if not entry and len(result) > 1:
            raise ValueError("定位条件匹配多条记录，无法确认唯一主键")
        return result


def table_from(meta, columns, *, entry=False):
    table = column_name(meta["Alias"])
    required = {"fid", "fentryid", "fseq"} if entry else {"fid"}
    if not required <= columns.get(table, set()):
        raise ValueError("运行期表与主键、分录列不匹配")
    props = meta["Properties"]
    locale = next((p["ItemType"] for p in props if p.get("_Type_") == "DynamicLocaleProperty"), {})
    locale_table = column_name(locale["Alias"]) if locale.get("Alias") else ""
    local = {p["Name"]: p["Alias"] for p in locale.get("Properties", []) if p.get("Name") and p.get("Alias")}
    fields = {}
    for p in props:
        key, kind = p.get("Name"), p.get("_Type_")
        if not key or kind not in TYPES or p.get("DbIgnore"):
            continue
        if kind == "MuliLangTextProp" and key in local:
            alias = column_name(local[key])
            if p.get("GL") and alias in columns[table]:
                fields[key] = dict(p, Alias=alias)
            elif not entry and {"fid", "flocaleid", alias} <= columns.get(locale_table, set()):
                fields[key] = dict(p, Alias=alias, locale=True)
        elif p.get("Alias") and column_name(p["Alias"]) in columns[table]:
            fields[key] = dict(p, Alias=column_name(p["Alias"]))
    return Table(table, fields, locale_table)


@dataclass
class Model:
    form: str
    app: str
    db: str
    head: Table
    entries: dict
    number: str
    status: str
    default_status: str
    auto: bool
    routes: dict
    operations: dict

    def route(self, view, operation):
        buttons = [(control, key) for control, items in self.routes[view].items()
                   for key, bindings in items.items() if operation in bindings]
        if not self.routes["operations"].get(operation) or len(buttons) != 1:
            raise ValueError(f"{self.form} 的 {view} 操作 {operation} 未登记或按钮不唯一")
        return buttons[0]

    def read(self, filters, fields, entries=None):
        with cursor(self.db) as query:
            selected = set(fields) | {self.status, self.number}
            if "enable" in self.head.fields:
                selected.add("enable")
            rows = self.head.select(query, selected, filters)
            if not rows:
                return None
            record, = rows
            record["number"] = record["fields"].pop(self.number)
            record["status"] = record["fields"].pop(self.status)
            if entries:
                record["entries"] = {key: self.entries[key].select(query, keys, {"id": record["id"]}, entry=True)
                                     for key, keys in entries.items()}
            return record

    def has_entries(self, identifier):
        from psycopg2 import sql

        with cursor(self.db) as query:
            for table in self.entries.values():
                query.execute(sql.SQL("SELECT 1 FROM public.{} WHERE fid=%s LIMIT 1").format(
                    sql.Identifier(table.name)), (identifier,))
                if query.fetchone():
                    return True
        return False


def verify_reference(prop, ref):
    from psycopg2 import sql

    meta = runtime_entity(reference_entity(prop))
    if prop["_Type_"] == "RefBillProp" and meta.get("_Type_") != "BillEntityType":
        raise ValueError("来源单据的运行期对象类型不一致")
    db = route_database(meta["DBRouteKey"])
    number_key = meta.get("NumberProp") or ("billno" if meta.get("_Type_") == "BillEntityType" else "number")
    identifiers = [f["Alias"] for f in meta["Properties"] if f.get("Name") == number_key and f.get("Alias")]
    if len(identifiers) != 1:
        raise ValueError(f'{prop["Name"]} 引用对象没有可独立回读的标准编号')
    table = sql.Identifier(column_name(meta["Alias"]))
    column = sql.Identifier(column_name(identifiers[0]))
    with cursor(db) as query:
        query.execute(sql.SQL("SELECT fid::text AS id FROM public.{} WHERE {}=%s LIMIT 2").format(table, column),
                      (ref["number"],))
        rows = query.fetchall()
    if len(rows) != 1 or rows[0]["id"] != ref["id"]:
        raise ValueError(f'{prop["Name"]} 引用对象的内码和编号不唯一或已变化')


def model_for(form, app=None):
    meta = runtime_entity(form)
    if (meta.get("_Type_") not in {"BasedataEntityType", "BillEntityType"} or meta.get("Name") != form or
            not meta.get("BizAppNumber") or app is not None and meta["BizAppNumber"] != app):
        raise ValueError("目标须为指定应用下唯一的运行期基础资料或单据")
    with cursor() as query:
        query.execute("SELECT fdata FROM public.t_meta_entitydesign WHERE fnumber=%s", (form,))
        designs = query.fetchall()
        if len(designs) != 1:
            raise ValueError("目标设计期实体不存在或不唯一")
        design = ElementTree.fromstring(designs[0]["fdata"])
        top = [node for node in design.findall("./Items/*") if node.tag in {"BaseEntity", "BillEntity"}]
        if len(top) != 1 or column_name(top[0].findtext("TableName")) != column_name(meta["Alias"]):
            raise ValueError("设计期及运行期的主表映射不一致")
        query.execute("SELECT fkey,fdata FROM public.t_meta_entity WHERE fnumber=%s AND ftype=13", (form,))
        operations = {r["fkey"].lower(): json.loads(r["fdata"]) for r in query.fetchall()}
    routes = read_operation_routes({}, owners={form})[form]
    binding = routes.get("binding", {})
    if binding.get("app") != meta.get("AppId") or binding.get("entity") != form:
        raise ValueError("运行期应用和列表路由不匹配")
    db = route_database(meta["DBRouteKey"])
    entry_types = {p["Name"]: p["ItemType"] for p in meta["Properties"] if p.get("_Type_") == "EntryProp"}
    names = [meta["Alias"], *(p["Alias"] for p in entry_types.values())]
    names += [p["ItemType"]["Alias"] for p in meta["Properties"] if p.get("_Type_") == "DynamicLocaleProperty"]
    with cursor(db) as query:
        query.execute("""SELECT table_name,column_name FROM information_schema.columns
                         WHERE table_schema='public' AND table_name=ANY(%s)""", ([column_name(n) for n in names],))
        columns = {}
        for row in query.fetchall():
            columns.setdefault(row["table_name"], set()).add(row["column_name"])
    head = table_from(meta, columns)
    entries = {k: table_from(v, columns, entry=True) for k, v in entry_types.items()
               if v.get("DBRouteKey") in (None, "", meta["DBRouteKey"])}
    number = "number" if meta["_Type_"] == "BasedataEntityType" else "billno"
    head.prop(number)
    status = meta.get("BillStatus")
    default = head.prop(status).get("DefValue")
    auto = top[0].findtext(".//CodeNumber") in {"true", "1"}
    return Model(form, meta["BizAppNumber"], db, head, entries, number, status, default, auto, routes, operations)
