"""Export an ordinary page ZIP from the target development portal."""
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.parse import urljoin, urlsplit

from database import cursor, portal_context
from metadata_portal import open_portal_app
from packages import MAX_PACKAGE, read_package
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


def export_cli(location, timeout, archive):
    import requests
    from dts_transport import form_id, objects, only

    phase = "打开导出窗口"
    try:
        with open_portal_app(location, timeout) as (client, pages, act, remaining):
            opened = act(pages, "bizcustomlistap", "itemClick", [{
                "bizappid": location["app_id"], "bizunitid": location["unit_id"],
                "bizid": location["form_id"], "biznumber": location["code"],
            }, "exportpage"])
            dialog = form_id(opened, "bos_devp_exportsource")
            act(dialog, "", "loadData")
            phase = "获取原生 ZIP"
            result = act(dialog, "confirm", "click")
            url = only((item["p"][0] for item in objects(result)
                        if item.get("a") in {"download", "openUrl", "openURL"}
                        and isinstance(item.get("p"), list) and item["p"]
                        and isinstance(item["p"][0], str) and item["p"][0]),
                       "平台未返回唯一的元数据下载地址")
            download_metadata_zip(client, url, archive, remaining)
    except requests.RequestException as error:
        raise ValueError(f"{phase}失败：{type(error).__name__}") from None


def download_metadata_zip(client, url, archive, remaining):
    base = urlsplit(client.base)
    target = urljoin(client.base + "/", url)
    route = urlsplit(target)
    if ((route.scheme, route.netloc) != (base.scheme, base.netloc) or
            route.path != base.path.rstrip("/") + "/tempfile/download.do"):
        raise ValueError("元数据下载地址不属于当前平台文件服务")
    with client.session.get(target, timeout=remaining(), stream=True, allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError(f"平台元数据下载失败（HTTP {response.status_code}）")
        size = 0
        with os.fdopen(os.open(archive, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
            for chunk in response.iter_content(chunk_size=128 * 1024):
                remaining()
                size += len(chunk)
                if size > MAX_PACKAGE:
                    raise ValueError("元数据 ZIP 超过 50 MB")
                output.write(chunk)


def export_metadata(args):
    location = metadata_location(args.form)
    output = args.output.absolute() if args.output else None
    if output and (output.suffix.lower() != ".zip" or not output.parent.is_dir() or os.path.lexists(output)):
        raise ValueError("请指定存在的目录和未被占用的 ZIP 文件名")
    with TemporaryDirectory(dir=output.parent if output else None) as staging:
        archive = Path(staging) / "export.zip"
        receipt = {}
        if args.transport == "cli":
            export_cli(location, args.timeout, archive)
        else:
            events = invoke("metadata-export", args.timeout, context=location, output=str(archive),
                            discardAfterVerify=not output, taskSpaceId=getattr(args, "task_space", None))
            if events:
                receipt = events[-1]
        scope, pages, digest = read_for_inspection(archive, location)
        if (scope != (location["app_id"], location["unit_id"]) or len(pages) != 1 or
                (pages[0].code, pages[0].design["id"]) != (args.form, location["form_id"])):
            raise ValueError("原生 ZIP 回读的页面、应用或分组与请求不一致")
        if receipt.get("browserExit") and (receipt.get("sha256") != digest or
                                           receipt.get("bytes") != archive.stat().st_size):
            raise ValueError("下载回执与页面原包不符，未保留文件，请核对原任务")
        if output:
            os.link(archive, output)
            if receipt.get("browserExit"):
                raise ValueError(f"浏览器异常退出，原包已核验并保留到 {output}，SHA-256 {digest}。请检查原任务空间，勿重复导出")
    print(json.dumps({"step": "metadata-export-verified", "transport": args.transport,
                      "form": args.form, "app": location["app_code"],
                      "unit": location["unit_name"], "sha256": digest, "output": str(output) if output else None},
                     ensure_ascii=False))
    return 0
