"""Read the target, its native code rules and their exact serial owners."""
import json
import re
from xml.etree import ElementTree

import environment
from database import cursor, route_database


def system_database():
    routes = environment.profile().get("dbRoutes", {})
    return route_database("sys" if "sys" in routes else "eip")


def target_info(app, form):
    if any(not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,99}", v) for v in (app, form)):
        raise ValueError("应用和业务对象须为技术编码")
    with cursor() as query:
        query.execute("""
            SELECT e.fid AS entity_id, a.fid AS app_id, a.falluserapp AS all_users,
                   e.fdata AS design, r.fdata AS runtime, m.ftablename AS storage,
                   m.fmodeltype AS model, m.fcodenumber AS selector_code,
                   m.fistemplate AS template, m.fnumberfieldkey AS number_key
            FROM public.t_meta_entitydesign e
            JOIN public.t_meta_bizapp a ON a.fid=e.fbizappid
            JOIN public.t_meta_entity r ON r.fnumber=e.fnumber AND r.ftype=11 AND r.fkey=r.fnumber
            LEFT JOIN public.t_meta_mainentityinfo m
              ON m.fid=e.fnumber AND m.fdentityid=e.fid AND m.fbizappid=a.fid
            WHERE e.fnumber=%s AND a.fnumber=%s LIMIT 2
        """, (form, app))
        rows = query.fetchall()
    if len(rows) != 1:
        raise ValueError("应用下无唯一的设计实体及运行态主实体，请核对应用和对象编码")
    row = rows[0]
    runtime = json.loads(row["runtime"])
    if runtime.get("Name") != form or runtime.get("BizAppNumber") != app:
        raise ValueError("运行实体与指定应用或对象不一致")
    design = ElementTree.fromstring(row["design"])
    control = design.findtext("./Items/*/BusinessControl/BusinessControl/CodeNumber")
    table = (runtime.get("Alias") or "").lower()
    prop = next((x for x in runtime.get("Properties", []) if x.get("Name") == row["number_key"] and
                 row["number_key"]), {})
    return {
        "app": app, "form": form, "app_id": row["app_id"], "entity_id": row["entity_id"],
        "all_users": row["all_users"], "route": runtime.get("DBRouteKey"), "table": table,
        "number_limit": prop.get("MaxLenth"), "model": row["model"], "code_number": control,
        "selector_code": row["selector_code"], "template": row["template"],
        "eligible": row["model"] in {"BaseFormModel", "BillFormModel"} and row["template"] == "0"
                    and row["selector_code"] == "1" and control not in {"0", "false"},
        "storage_verified": bool(re.fullmatch(r"[a-z][a-z0-9_]*", table)) and
                            table == (row["storage"] or "").lower() ==
                            design.findtext("./Items/*/TableName", "").lower(),
    }


def require_empty_target(target):
    """Cleanup never uses a preview number or a string prefix as a reference check."""
    from psycopg2 import sql

    if not target["storage_verified"] or target["all_users"] != "0":
        raise ValueError("专属测试规则须位于非全员应用，且实体表映射一致")
    with cursor() as query:
        query.execute("""
            SELECT fid FROM public.t_meta_mainentityinfo WHERE lower(ftablename)=%s LIMIT 2
        """, (target["table"],))
        rows = query.fetchall()
    if len(rows) != 1 or rows[0]["fid"] != target["form"]:
        raise ValueError("业务表并非该对象独占，禁止认领或清理专属流水")
    with cursor(route_database(target["route"])) as query:
        query.execute(sql.SQL("SELECT 1 FROM public.{} LIMIT 1").format(sql.Identifier(target["table"])))
        if query.fetchone():
            raise ValueError("业务表仍有记录，禁止认领或清理专属流水")


def read_rules(target, *, name=None):
    with cursor(system_database()) as query:
        query.execute("""
            SELECT r.fid AS id, r.fnumber AS number, l.fname AS name, r.fbizobjectid AS object,
                   r.fenable AS enabled, r.fstatus AS status, r.fispreset AS preset,
                   r.fcreatorid::text AS creator, r.fmodifierid::text AS modifier,
                   r.fcreatetime::text AS created, r.xmin::text AS revision,
                   r.fisupdaterecover AS renumber, r.fismodifiable AS editable,
                   r.fisaddview AS preview, trim(r.fsplitsign) AS separator,
                   r.fisfillwithzero AS zero_fill, r.fisautoincrlength AS extend_length,
                   trim(coalesce(r.ffiltercondition, '')) <> '' AS conditional,
                   EXISTS(SELECT 1 FROM public.t_cr_seqsegment s WHERE s.fcoderuleid=r.fid) AS segmented,
                   EXISTS(SELECT 1 FROM public.t_cr_appcondition c WHERE c.fid=r.fid) AS conditions,
                   EXISTS(SELECT 1 FROM public.t_cr_coderule_r2 t WHERE t.fid=r.fid AND t.frefstatus <> '0'
                          UNION ALL SELECT 1 FROM public.t_cr_coderule_r3 t WHERE t.fid=r.fid AND t.frefstatus <> '0')
                       AS referenced
            FROM public.t_cr_coderule r
            LEFT JOIN public.t_cr_coderule_l l ON l.fid=r.fid AND l.flocaleid='zh_CN'
            WHERE lower(r.fbizobjectid)=lower(%s) OR r.fbizobjectid=%s ORDER BY r.fid LIMIT 51
        """, (target["form"], target["entity_id"]))
        rows = [dict(row, orgs=[], parts=[]) for row in query.fetchall()]
        index = {row["id"]: row for row in rows}
        if len(rows) > 50 or len(index) != len(rows):
            raise ValueError("规则归属重复或超过 50 条，不能确定操作范围")
        if name:
            query.execute("SELECT 1 FROM public.t_cr_coderule_l WHERE fname=%s LIMIT 1", (name,))
            if query.fetchone():
                raise ValueError("已有同名编码规则，未新增")
        if index:
            query.execute("""
                SELECT fid AS id, forgid::text AS org_id, fisincludesuborg AS include_sub
                FROM public.t_cr_apporg WHERE fid=ANY(%s) ORDER BY fid,fseq LIMIT 501
            """, (list(index),))
            orgs = query.fetchall()
            if len(orgs) > 500:
                raise ValueError("组织范围超过 500 条，请缩小核对范围")
            for org in orgs:
                index[org["id"]]["orgs"].append({"id": org["org_id"], "include_sub": org["include_sub"]})
            query.execute("""
                SELECT fid AS id, fseq AS seq, fattributetype AS kind, trim(fformat) AS value,
                       flength AS digits, finitial AS initial, fstep AS step, trim(fsplitsign) AS separator,
                       fissplitsign AS separated, fissortitem AS grouped, fisvisable AS visible
                FROM public.t_cr_coderuleentry WHERE fid=ANY(%s) ORDER BY fid,fseq LIMIT 1001
            """, (list(index),))
            parts = query.fetchall()
            if len(parts) > 1000:
                raise ValueError("编码分段超过回读上限")
            for part in parts:
                index[part.pop("id")]["parts"].append(dict(part))
    return rows


def read_serials(rule_id):
    with cursor(system_database()) as query:
        query.execute("""
            SELECT 'max' AS kind, fid AS id, fcoderuleid AS rule_id, fmaxserial AS value,
                   trim(fsortitemvalue) AS basis, trim(fseqsegmententryid) AS segment,
                   fcreatorid::text AS creator, xmin::text AS revision
            FROM public.t_cr_maxserial WHERE fcoderuleid=%s
            UNION ALL
            SELECT 'gap',fid,fcoderuleid,fserial,trim(fsortitemvalue),trim(fseqsegmententryid),
                   fcreatorid::text,xmin::text
            FROM public.t_cr_intermitno WHERE fcoderuleid=%s ORDER BY kind,id LIMIT 501
        """, (rule_id, rule_id))
        serials = [dict(x) for x in query.fetchall()]
    if len(serials) > 500:
        raise ValueError("流水超过 500 行，未截断或提交操作")
    return serials


def verify_deleted(rule_id):
    with cursor(system_database()) as query:
        query.execute("""
            SELECT EXISTS(SELECT 1 FROM public.t_cr_coderule WHERE fid=%s
                UNION ALL SELECT 1 FROM public.t_cr_coderuleentry WHERE fid=%s
                UNION ALL SELECT 1 FROM public.t_cr_coderule_l WHERE fid=%s
                UNION ALL SELECT 1 FROM public.t_cr_apporg WHERE fid=%s
                UNION ALL SELECT 1 FROM public.t_cr_appcondition WHERE fid=%s
                UNION ALL SELECT 1 FROM public.t_cr_seqsegment WHERE fcoderuleid=%s
                UNION ALL SELECT 1 FROM public.t_cr_maxserial WHERE fcoderuleid=%s
                UNION ALL SELECT 1 FROM public.t_cr_intermitno WHERE fcoderuleid=%s) AS remains
        """, (rule_id,) * 8)
        return not query.fetchone()["remains"]
