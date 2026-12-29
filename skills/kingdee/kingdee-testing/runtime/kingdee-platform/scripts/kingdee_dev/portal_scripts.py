"""Preview, publish and verify native KingScript deployments."""
import json
from argparse import Namespace
import environment
from hashlib import sha256
from pathlib import Path
import re
import secrets
from xml.etree import ElementTree

from database import cursor
from dts_transport import objects
from portal_script_bindings import read_script_bindings
from portal_ops import app_data, emit, ensure_owner, read_app, require, session, unique, values


WIZARD = "bos_devp_scriptimport"
ATTACHMENT = "attachmentpanelap"
FIELDS = {"id": "id", "number": "number", "name": "scriptname", "kind": "scripttype",
          "appid": "bizappid", "unitid": "bizunitid", "isv": "isv", "class_name": "classname",
          "engine": "enginetype", "module": "scriptmodule"}
CONTENTS = {"source_sha256": "context", "compiled_sha256": "compile", "map_sha256": "srcmap"}


def digest(value):
    return sha256(value.encode()).hexdigest() if value and value.strip() else None


def script_package(path, app, group, number):
    require(path.suffix.lower() == ".ks" and path.is_file()
            and 0 < path.stat().st_size < 1048576, "请传入小于 1 MiB 的单脚本 .ks")
    require(re.fullmatch(r"[a-zA-Z0-9_]+\.ks", path.name) is not None, "脚本文件名仅支持字母、数字和下划线")
    content = path.read_bytes()
    xml = content.decode("utf-8-sig")
    require(len(content) < 1048576 and not re.search(r"<!\s*(?:DOCTYPE|ENTITY)", xml, re.I),
            "部署文件不能含文档类型、实体声明或超过大小限制")
    root = ElementTree.fromstring(xml)
    require(root.tag == "DeployScript" and [n.tag for n in root] == ["Scripts", "BOSVersion"],
            "脚本部署文件的原生格式不匹配")
    entry = unique(root.find("Scripts"), "部署包脚本")
    require(entry.tag == "KScript" and all(not n.attrib and not len(n) for n in entry)
            and len(entry) == len({n.tag for n in entry}), "部署包必须只含一个字段无重复的 KScript")
    spec = {key: entry.findtext(tag) for key, tag in FIELDS.items()}
    require(spec["number"] == number and spec["id"] and re.fullmatch(r"[0-9a-zA-Z=+/]{3,50}", spec["id"]),
            "脚本编号或内码与部署目标不符")
    expected_owner = (app["id"], group["id"], app["isv"])
    require((spec["appid"], spec["unitid"], spec["isv"]) == expected_owner, "脚本应用、功能分组或开发商不匹配")
    module = f'@cosmic/{app["cloud_code"]}'
    require(spec["module"] == module and spec["class_name"] == f'{module}/{app["code"]}/{number}.ts',
            "脚本模块或注册路径与目标云、应用和编码不匹配")
    require(spec["engine"] == "1" and spec["kind"] and re.fullmatch(r"[1-9][0-9]?", spec["kind"])
            and spec["name"] and spec["name"].strip() == spec["name"], "脚本引擎、类型或名称不完整")
    require(not any(entry.findtext(field) not in (None, "") for field in ("formid", "pageid", "relations")),
            "单脚本部署不可同时传入表单挂载")
    spec.update({key: digest(entry.findtext(tag)) for key, tag in CONTENTS.items()})
    require(spec["source_sha256"] and spec["compiled_sha256"], "需要同时提供源码和目标平台的编译产物")
    return spec, content


def script_state(number, *, identifier=None, class_name=None, target_app=None):
    with cursor() as query:
        query.execute("""
            SELECT fid AS id, fscriptnumber AS number, fscriptname AS name, fscripttype AS kind,
                   fbizappid AS appid, fbizunitid AS unitid, fisv AS isv, fclassname AS class_name,
                   fenginetype AS engine, fscriptmodule AS module, fmodifydate::text AS modified,
                   fcreater::text AS creator,
                   fscriptcontext_tag AS context, fscriptcompile_tag AS compile, fscriptsrcmap_tag AS srcmap
            FROM public.t_meta_pluginscript
            WHERE lower(fscriptnumber)=lower(%s) OR fid=%s OR fclassname=%s LIMIT 2
        """, (number, identifier, class_name))
        rows = query.fetchall()
        if not rows:
            return None
        row = dict(unique(rows, "脚本编号、内码或类路径"))
        require(row["number"] == number and (identifier is None or row["id"] == identifier)
                and (class_name is None or row["class_name"] == class_name), "脚本编号、内码或类路径冲突")
        row.update(script_references(query, row, target_app=target_app))
    row.update({key: digest(row.pop(tag)) for key, tag in CONTENTS.items()})
    return row


def script_references(query, row, *, target_app=None):
    query.execute("""
        SELECT r.fpageid AS page, f.fnumber AS form, r.fenable AS enabled
        FROM public.t_meta_scriptrelpage r LEFT JOIN public.t_meta_formdesign f ON f.fid=r.fpageid
        WHERE r.fscriptid=%s ORDER BY r.fpageid, r.fid LIMIT 1001
    """, (row["id"],))
    pages = [dict(page) for page in query.fetchall()]
    require(len(pages) <= 1000, "脚本关系表挂载超过查询上限")
    return {"pages": pages, "bindings": read_script_bindings(query, row, pages, target_app=target_app)}


def references_for(row, *, target_app=None):
    with cursor() as query:
        return script_references(query, row, target_app=target_app)


def group_for(args, app):
    require(app and app["cloud"] == args.cloud, "应用或所属云未匹配")
    group = unique((g for g in app["groups"] if g["code"] == args.group), "应用内功能分组编码")
    unique((g for g in app["groups"] if g["name"] == group["name"]), "应用内回显的功能分组名称")
    return group


def ensure_scope(row, app, group):
    require(not row or (row["appid"], row["unitid"], row["isv"]) == (app["id"], group["id"], app["isv"]),
            "脚本已有归属与目标应用、分组或开发商不符")


def public_script(row):
    return {key: value for key, value in row.items() if key != "creator"} if row else None


def open_script_manager(portal, app):
    kde, _ = portal.child(portal.app_list(), "goto_scriptmanager", app_data(app), "bos_devp_kde")
    return kde


def upload_script(portal, page, path, content):
    from requests import RequestException

    mime = "application/octet-stream"
    attachment = {"uid": secrets.token_hex(23), "name": path.name, "size": len(content), "type": mime}
    portal.action(page, ATTACHMENT, "beforeUpload", [[attachment]])
    client = portal.client
    try:
        response = client.session.post(
            client.base + "/attachment/uploadFile.do",
            data={"urlType": "pc", "key": "1_" + ATTACHMENT, "url": path.name, "appId": "bos",
                  "fId": WIZARD, "pageId": page},
            files={"file": (path.name, content, mime)},
            headers={"kd-csrf-token": client.csrf, "x-requested-with": "XMLHttpRequest"},
            timeout=client.timeout, allow_redirects=False,
        )
    except RequestException:
        raise ValueError("平台文件暂存响应未确认，尚未提交脚本部署") from None
    require(response.status_code == 200, f"文件服务返回 HTTP {response.status_code}，尚未提交脚本部署")
    staged = response.json()
    require(isinstance(staged, dict) and staged.get("status") == "success"
            and str(staged.get("size")) == str(len(content))
            and isinstance(staged.get("url"), str) and staged["url"], "文件服务未确认脚本完整暂存")
    now = path.stat().st_mtime_ns // 1_000_000
    attachment.update(status="success", url=staged["url"], lastModified=now, uploadTime=now,
                      createdate=now, createtime=now, creator=staged.get("creator") or {})
    portal.action(page, ATTACHMENT, "upload", [[attachment]])


def receipt(row, brief):
    result = public_script(row)
    if not result or not brief:
        return result
    fields = ("id", "number", "class_name", "modified", *CONTENTS)
    return {**{k: result[k] for k in fields},
            "bindings": {k: result["bindings"][k] for k in ("status", "sha256")}}


def run_script(args):
    app = read_app(args.app)
    group = group_for(args, app)
    if args.mode != "import":
        row = script_state(args.number)
        ensure_scope(row, app, group)
        if args.mode == "show":
            emit("script-show", app=args.app, group=args.group, script=receipt(row, getattr(args, "brief", False)))
            return 0 if bool(row) == (args.expect == "present") else 1
        return delete_script(args, app, group, row)

    spec, content = script_package(args.path, app, group, args.number)
    def find(*, target_app=None):
        return script_state(spec["number"], identifier=spec["id"], class_name=spec["class_name"], target_app=target_app)

    row = find()
    ensure_scope(row, app, group)
    require((row is None and args.replace_revision is None)
            or (row and row["modified"] == args.replace_revision and row["kind"] == spec["kind"]),
            "更新脚本需指定上次回读的 --replace-revision，且保持脚本类型")
    scope_app = None if row else app["id"]
    previous = {key: row[key] for key in ("pages", "bindings")} if row else references_for(spec, target_app=scope_app)
    emit("script-import-preview", app=args.app, group=args.group, revision=row and row["modified"],
         package_sha256=sha256(content).hexdigest(), script=spec, **previous)
    require(previous["bindings"]["status"] != "unknown", "脚本挂载存在不可判定项，未部署")
    if previous["bindings"]["status"] == "bound" or args.binding_sha256 is not None:
        require(args.binding_sha256 == previous["bindings"]["sha256"],
                "已有页面或操作引用脚本，请核准影响并传入对应的 --binding-sha256")
    if not args.apply:
        return 0
    return publish(args, app, group, spec, content, row, previous, find)


def publish(args, app, group, spec, content, row, previous, find):
    scope_app = None if row else app["id"]
    with session(args.timeout) as portal:
        ensure_owner(portal, app)
        audit = ElementTree.fromstring(content).find("./Scripts/KScript")
        require(audit.findtext("modifier_id") == str(portal.client.user_id)
                and audit.findtext("creater_id") == (row["creator"] if row else str(portal.client.user_id)),
                "部署包须由当前授权用户登记修改者，并核对创建者")
        kde = open_script_manager(portal, app)
        page, state = portal.child(kde, "importscript", {"nodeid": group["id"]}, WIZARD)
        fields = values(state)
        # The server populates the hidden IDs from the group node. Only the group label is rendered.
        require(fields.get("importposition") == group["name"]
                and fields.get("bizappid", app["id"]) == app["id"]
                and fields.get("bizunitid", group["id"]) == group["id"],
                "脚本导入窗口未回显目标应用和分组")
        upload_script(portal, page, args.path, content)
        require(read_app(args.app) == app and find(target_app=scope_app) == row
                and (row or references_for(spec, target_app=scope_app) == previous),
                "应用、分组、脚本或挂载在提交前发生变化")
        error = None
        try:
            reply = portal.click(page, "import")
        except (ValueError, OSError) as failure:
            error = failure
            reply = []
        saved = find(target_app=scope_app)
        changed = bool(saved and (not row or (saved["modified"] != row["modified"])))
        matches = changed and all(saved[key] == value for key, value in spec.items())
        matches = (matches and saved["creator"] == audit.findtext("creater_id")
                   and all(saved[key] == value for key, value in previous.items()))
        emit("script-import-readback", passed=bool(matches), response_received=error is None,
             result_actions=[x["a"] for x in reply if isinstance(x, dict) and "a" in x],
             script=receipt(saved, getattr(args, "brief", False)))
        require(matches, "脚本部署结果未确认，请查看已回读版本、文件摘要和挂载，再决定后续")
    return 0


def delete_script(args, app, group, row):
    require(row and row["id"] == args.id and row["modified"] == args.revision, "删除需匹配脚本内码及回读版本")
    emit("script-delete-precheck", app=args.app, group=args.group, script=public_script(row))
    require(row["bindings"]["status"] == "unbound", "脚本仍有挂载或挂载不能完整核实，已停止删除")
    require(app["visible"] == app["runtime_visible"] == "0" and app["status"] == app["runtime_status"] == "1",
            "仅清理隐藏、禁用应用内未挂载的脚本")
    emit("script-delete-preview", app=args.app, group=args.group, script=public_script(row))
    if not args.apply:
        return 0
    with session(args.timeout) as portal:
        ensure_owner(portal, app)
        require(row["creator"] == str(portal.client.user_id), "删除须与脚本的创建身份一致")
        kde = open_script_manager(portal, app)
        # A nonempty scriptpos makes KDE unbind a form before deleting. This script has no form.
        page, state = portal.child(kde, "deletescript", {"nodeid": row["id"]}, "bos_devportal_confirmdel")
        prompts = [x["text"] for x in objects(state) if x.get("k") == "message" and x.get("text")]
        toggles = values(state)
        require(prompts == [f'是否确定删除脚本“{row["name"]}”？']
                and toggles.get("isdelsvnmetadata") is False
                and toggles.get("isdelgitmetadata", False) is False,
                "脚本删除窗口未确认精确目标和保留版本库")
        require(read_app(args.app) == app and script_state(args.number) == row, "应用或脚本在删除前变化")
        try:
            portal.click(page, "btnok")
        except (ValueError, OSError):
            if script_state(args.number, identifier=args.id) is not None:
                raise
        actual = script_state(args.number, identifier=args.id)
        remaining = {key: actual[key] for key in ("pages", "bindings")} if actual else references_for(row)
        passed = actual is None and remaining["bindings"]["status"] == "unbound"
        emit("script-delete-readback", passed=passed, script=public_script(actual), **remaining)
        require(passed, "脚本、关系、设计或运行引用未确认清空，请核对原操作记录")
    return 0


def batch_entries(args):
    def unique_keys(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "清单字段重复")
        return result

    manifest = args.path.resolve(strict=True)
    entries = json.loads(manifest.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    require(isinstance(entries, list) and entries, "批次应为非空数组")
    seen = set()
    for item in entries:
        require(isinstance(item, dict) and {"path", "number"} <= item.keys() <= {"path", "number", "preview"}
                and all(isinstance(x, str) and x.strip() for x in item.values()), "批次字段不完整")
        number = item["number"].lower()
        require(re.fullmatch("[a-z0-9_]+", number) and number not in seen, "脚本编码非法或重复")
        seen.add(number)
        path = (manifest.parent / item["path"]).resolve()
        require(manifest.parent in path.parents, "脚本必须位于该清单目录内")
        item["path"] = path
    return entries


def batch_script(args):
    entries = batch_entries(args)
    app = read_app(args.app)
    group = group_for(args, app)
    failures = 0
    ready = []
    # Finish the complete preview before the first upload. Only independent scripts belong here.
    for item in entries:
        number = item["number"]
        try:
            spec, content = script_package(item["path"], app, group, number)
            row = script_state(number, identifier=spec["id"], class_name=spec["class_name"])
            ensure_scope(row, app, group)
            require(not row or (row["kind"] == spec["kind"] and row["modified"]), "脚本类型或版本不匹配")
            refs = ({k: row[k] for k in ("pages", "bindings")} if row
                    else references_for(spec, target_app=app["id"]))
            bindings = refs["bindings"]
            require(bindings["status"] in ("bound", "unbound") and bindings["sha256"], "挂载未查清")
            changed = [k for k in spec if not row or row[k] != spec[k]]
            action = "create" if not row else "update" if changed else "unchanged"
            package = sha256(content).hexdigest()
            # Includes the exact observed revision, metadata bindings, relationship rows and package bytes.
            preview = digest(json.dumps([environment.selected, args.cloud, args.app, args.group,
                                        number, package, row, refs], sort_keys=True, ensure_ascii=False))
            emit("script-batch-preview", number=number, action=action, changed=changed,
                 revision=row and row["modified"], package_sha256=package, preview=preview,
                 bindings={k: bindings[k] for k in ("status", "sha256")})
            if args.apply:
                require(item.get("preview") == preview, "未核准本次预览或制品、版本、挂载发生变化")
            if action == "unchanged":
                emit("script-show", app=args.app, group=args.group, script=receipt(row, True))
            elif args.apply:
                ready.append((item, row, refs, package))
        except (OSError, ValueError, ElementTree.ParseError) as exc:
            failures += 1
            emit("script-batch-blocked", number=number, reason=str(exc))

    for item, row, refs, package in ready:
        number = item["number"]
        try:
            spec, content = script_package(item["path"], app, group, number)
            require(sha256(content).hexdigest() == package, "预览后文件已变更")
            def find(*, target_app=None):
                return script_state(number, identifier=spec["id"], class_name=spec["class_name"], target_app=target_app)
            options = Namespace(**{**vars(args), "path": item["path"], "number": number, "brief": True})
            publish(options, app, group, spec, content, row, refs, find)
        except (OSError, ValueError, ElementTree.ParseError) as exc:
            failures += 1
            emit("script-batch-unverified", number=number, reason=str(exc), next="READ_BACK")
    return int(bool(failures))


def add_script_command(commands):
    parser = commands.add_parser("script", help="原生 KingScript 导入发布、版本回读及清理")
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("show", "import", "delete", "batch"):
        action = modes.add_parser(mode)
        action.add_argument("--app", required=True)
        action.add_argument("--cloud", required=True)
        action.add_argument("--group", required=True, help="功能分组编码")
        if mode != "batch":
            action.add_argument("--number", required=True, help="脚本编码")
        if mode == "show":
            action.add_argument("--brief", action="store_true", help="仅回读脚本标识、版本和摘要")
        action.add_argument("--timeout", type=int, default=90)
        action.set_defaults(handler=run_script, verify_timeout=0)
        if mode == "show":
            action.add_argument("--expect", choices=("present", "absent"), default="present")
        else:
            action.add_argument("--apply", action="store_true")
        if mode == "batch":
            action.add_argument("path", type=Path, help="同一分组的独立脚本 JSON 清单")
            action.set_defaults(handler=batch_script)
        elif mode == "import":
            action.add_argument("path", type=Path)
            action.add_argument("--replace-revision")
            action.add_argument("--binding-sha256", help="变更已有挂载的脚本时须匹配本次核查的挂载摘要")
        elif mode == "delete":
            action.add_argument("--id", required=True)
            action.add_argument("--revision", required=True)
