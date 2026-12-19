"""Export an ordinary page ZIP from the target development portal."""
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from database import cursor, portal_context
from packages import read_package
from runner import invoke


def metadata_location(code):
    if not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,79}", code):
        raise ValueError("元数据页面编码格式无效")
    with cursor() as query:
        query.execute("""
            SELECT f.fid AS form_id, f.fbizappid AS app_id, r.fbizunitid AS unit_id
            FROM public.t_meta_formdesign f
            JOIN public.t_meta_bizunitrelform r ON r.fformid = f.fid AND r.fbizappid = f.fbizappid
            WHERE f.fnumber = %s LIMIT 2
        """, (code,))
        rows = query.fetchall()
    if len(rows) != 1:
        raise ValueError("页面及所属开发应用、功能分组没有唯一匹配")
    location = dict(rows[0])
    return {**portal_context(location["app_id"], location["unit_id"]), "form_id": location["form_id"], "code": code}


def read_for_inspection(path, location=None):
    def resolve_shared(code, form_id, entity_id, app_id, unit_id):
        if location is not None and (code, form_id, app_id, unit_id) != (
                location["code"], location["form_id"], location["app_id"], location["unit_id"]):
            raise ValueError("共享实体页面与原生导出请求不一致")
        with cursor() as query:
            query.execute("""
                SELECT e.fnumber AS entity_number
                FROM public.t_meta_formdesign f
                JOIN public.t_meta_bizunitrelform r ON r.fformid = f.fid AND r.fbizappid = f.fbizappid
                JOIN public.t_meta_entitydesign e ON e.fid = f.fentityid
                JOIN public.t_meta_formdesign parent ON parent.fnumber = e.fnumber AND parent.fentityid = e.fid
                WHERE f.fnumber = %s AND f.fid = %s AND f.fentityid = %s
                  AND f.fbizappid = %s AND r.fbizunitid = %s AND parent.fid <> f.fid
                LIMIT 2
            """, (code, form_id, entity_id, app_id, unit_id))
            rows = query.fetchall()
        number = rows[0]["entity_number"] if len(rows) == 1 else None
        if not (number or "").strip() or number.strip().casefold() == code.casefold():
            raise ValueError("当前环境未能唯一确认该表单引用另一表单的同名实体")
        return {"id": entity_id, "number": number}

    return read_package(path, resolve_shared=resolve_shared)


def export_metadata(args):
    location = metadata_location(args.form)
    output = args.output.absolute() if args.output else None
    if output and (output.suffix.lower() != ".zip" or not output.parent.is_dir() or os.path.lexists(output)):
        raise ValueError("请指定存在的目录和未被占用的 ZIP 文件名")
    with TemporaryDirectory(dir=output.parent if output else None) as staging:
        archive = Path(staging) / "export.zip"
        invoke("metadata-export", args.timeout, context=location, output=str(archive), discardAfterVerify=not output)
        scope, pages, digest = read_for_inspection(archive, location)
        if scope != (location["app_id"], location["unit_id"]) or len(pages) != 1 or pages[0].code != args.form:
            raise ValueError("原生 ZIP 回读的页面、应用或分组与请求不一致")
        if output:
            os.link(archive, output)
    print(json.dumps({"step": "metadata-export-verified", "form": args.form, "app": location["app_code"],
                      "unit": location["unit_name"], "sha256": digest, "output": str(output) if output else None},
                     ensure_ascii=False))
    return 0
