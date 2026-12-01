"""Native bill fixtures and verification on the mapped DEV business database."""
from collections import Counter
import re
from xml.etree import ElementTree

from packages import file_sha256
from database import route_database, cursor, runtime_entity


def bill_context(form):
    entity = runtime_entity(form)
    route = entity.get("DBRouteKey")
    database = route_database(route)
    with cursor() as query:
        query.execute("SELECT fdata FROM t_meta_entitydesign WHERE fnumber = %s", (form,))
        row = query.fetchone()
    if not row:
        raise ValueError("业务对象没有设计期实体")
    xml = ElementTree.fromstring(row["fdata"])
    table = xml.findtext("./TableName") or xml.findtext(".//TableName")
    if not table or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]+", table):
        raise ValueError("未找到可回读的单据主表")
    with cursor(database) as query:
        query.execute("""
            SELECT column_name FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = %s
        """, (table.lower(),))
        columns = {row["column_name"] for row in query.fetchall()}
    number_column = next((column for column in ("fnumber", "fbillno") if column in columns), None)
    if "fid" not in columns or not number_column:
        raise ValueError("单据主表缺少可按编码核查的内码和编码字段")
    return {
        "form": form, "app": entity["BizAppNumber"], "name": entity["DisplayName"]["zh_CN"],
        "database": database, "table": table.lower(),
        "numberColumn": number_column, "numberField": number_column[1:],
        "columns": sorted(columns & {"fname", "fenable", "fstatus", "fdocumentstatus", "fbillstatus"}),
    }


def bill_rows(context, numbers):
    from psycopg2 import sql

    number = sql.Identifier(context["numberColumn"])
    fields = [sql.Identifier("fid"), sql.SQL("{} AS fnumber").format(number), *map(sql.Identifier, context["columns"])]
    statement = sql.SQL("SELECT {} FROM public.{} WHERE {} = ANY(%s) ORDER BY fnumber, fid").format(
        sql.SQL(", ").join(fields), sql.Identifier(context["table"]), number
    )
    with cursor(context["database"]) as query:
        query.execute(statement, (list(numbers),))
        return [dict(row) for row in query.fetchall()]


def check_bill_numbers(form, numbers, rows, expect):
    if expect is None:
        return {"form": form, "rows": rows}, True
    occurrences = Counter(row["fnumber"] for row in rows)
    counts = {code: occurrences[code] for code in numbers}
    expected = 1 if expect == "present" else 0
    passed = all(count == expected for count in counts.values())
    return {"step": "bill-check", "form": form, "expect": expect, "counts": counts, "passed": passed}, passed


def workbook_keys(path, form, number_field, header_row, data_row):
    from openpyxl import load_workbook

    if path.suffix.lower() != ".xlsx" or path.stat().st_size > 50 * 1024 * 1024:
        raise ValueError("请传入平台模板生成的不超过 50 MB 的 XLSX")
    digest = file_sha256(path)
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        sheet.reset_dimensions()
        title = sheet.cell(1, 1).value
        if isinstance(title, str) and " # " in title and title.rsplit(" # ", 1)[-1].strip() != form:
            raise ValueError("工作簿原生模板标记与目标单据不一致")
        header = list(next(sheet.iter_rows(min_row=header_row, max_row=header_row, values_only=True), ()))
        if header.count(number_field) != 1:
            raise ValueError(f"请指定含唯一 {number_field} 技术列的表头行")
        index = header.index(number_field)
        name_index = header.index("name.zh_CN") if "name.zh_CN" in header else None
        rows = {}
        for row in sheet.iter_rows(min_row=data_row, values_only=True):
            if not any(value is not None and value != "" for value in row):
                continue
            code = row[index]
            if not isinstance(code, str) or not code.strip() or code.strip() in rows:
                raise ValueError("每张单据须有唯一的文本编码。多行单据请使用适用的分录模板校验方式")
            rows[code.strip()] = row[name_index] if name_index is not None else None
        if not rows or len(rows) > 1000:
            raise ValueError("当前批次须包含 1 至 1000 张可独立按编码核对的单据")
        return rows, digest, {column for column in header if isinstance(column, str)}
    finally:
        workbook.close()
