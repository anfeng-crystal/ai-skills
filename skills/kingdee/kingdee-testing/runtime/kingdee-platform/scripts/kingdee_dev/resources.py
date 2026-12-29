"""Read actual platform identifiers for platform feature tests."""
from database import route_database, cursor
import environment
from xml.etree import ElementTree

# Each entry limits the query to the fields needed to identify and load a sample.
SOURCES = {
    "conversion-rule": (None, "t_botp_convertrule",
                        ("fid", "fsourceentitynumber", "ftargetentitynumber", "fversion", "fenabled")),
    "writeback-rule": (None, "t_botp_writebackrule",
                       ("fid", "fsourceentitynumber", "ftargetentitynumber", "fversion", "fsysstatus", "fcuststatus")),
    "service-flow": ("eip", "t_isc_service_flow", ("fid", "fnumber", "fstatus", "fenable", "fversion")),
    "junit": ("sys", "t_bas_unittestdetail", ("fid", "fnumber", "ftype", "fobject", "freleasetype")),
    "workflow-design": ("wfs", "t_wf_model", ("fid", "fnumber", "fname", "fversion", "fentrabill")),
    "workflow-management": ("wfs", "t_wf_procdef", ("fid", "fmodelid", "fname", "fversion", "fenable")),
    "query-analyzer": (None, "t_meta_formdesign", ("fid", "fnumber", "fmodeltype", "fversion", "fenabled")),
    "schedule-plan": ("sys", "t_sch_schedule", ("fid", "fnumber", "fjobid", "fstatus", "ftimezoneid")),
    "schedule-job": ("sys", "t_sch_job", ("fid", "fnumber", "fjobtype", "fstatus", "ftasktrace")),
    "schedule-program": ("sys", "t_sch_taskdefine", ("fid", "fnumber", "fclassname", "fappid", "fplugintype")),
    "schedule-run": ("sys", "t_sch_task", ("fid", "fnumber", "fjobid", "fscheduleid", "fstatus", "ftraceid")),
    "api-development": ("sys", "t_open_apiservice", ("fid", "fnumber", "fbizobject", "fstatus", "fenable")),
    "api-case": ("sys", "t_openapi_test_case", ("fid", "fnumber", "fname", "fapiid", "fstatus", "fenable")),
}

PLATFORM_FORMS = {
    "conversion-rule": ("botp_crlist", False),
    "writeback-rule": ("botp_writebackrule", False),
    "service-flow": ("isc_service_flow", True),
    "junit": ("ide_unit_test", True),
    "workflow-design": ("wf_model", True),
    "workflow-management": ("wf_processdefinition", True),
    "query-analyzer": ("bd_ksql_query_function", False),
    "schedule-plan": ("sch_schedule", True),
    "schedule-job": ("sch_job", True),
    "schedule-program": ("sch_taskdefine", True),
    "schedule-run": ("sch_task", True),
    "api-development": ("openapi_apilist", True),
    "api-case": ("openapi_test_case", True),
}


def schedule_program(plan):
    with cursor(route_database("sys")) as query:
        query.execute("""
            SELECT s.fnumber AS plan, j.fnumber AS job, d.fid AS program_id, d.fnumber AS program_code,
                   d.fclassname AS program_class, d.fplugintype AS program_type, j.ftaskclassname AS job_class,
                   j.fjobtype AS job_type, j.frunmode AS run_mode, j.ftimeout AS timeout
            FROM public.t_sch_schedule s
            JOIN public.t_sch_job j ON j.fid = s.fjobid
            JOIN public.t_sch_taskdefine d ON d.fid = j.ftaskdefineid
            WHERE s.fnumber = %s LIMIT 2
        """, (plan,))
        matches = query.fetchall()
        if len(matches) != 1:
            raise ValueError("调度计划未关联唯一的作业和执行程序")
        program = dict(matches[0])
        query.execute("""
            SELECT fparamname AS name, fparamtype AS type, fmust AS required
            FROM public.t_sch_taskdefentry WHERE fid = %s ORDER BY fseq LIMIT 100
        """, (program["program_id"],))
        program["parameters"] = [dict(row) for row in query.fetchall()]
        return program


def read_resource(resource, filters, maximum):
    environment.require_project_config()
    from psycopg2 import sql

    route, table, fields = SOURCES[resource]
    filters = dict(filters)
    if resource == "query-analyzer":
        filters.setdefault("fnumber", "bd_ksql_query_function")
    if any(key not in fields for key in filters):
        raise ValueError("可查询的字段为 " + ", ".join(fields))
    conditions = [sql.SQL("{} = %s").format(sql.Identifier(key)) for key in filters]
    condition = sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
    query = sql.SQL("SELECT {} FROM public.{}{} ORDER BY fid DESC LIMIT %s").format(
        sql.SQL(", ").join(map(sql.Identifier, fields)), sql.Identifier(table), condition
    )
    with cursor(route_database(route) if route else None) as conn:
        conn.execute(query, (*filters.values(), maximum))
        return [dict(row) for row in conn.fetchall()]


def junit_result(case_id):
    with cursor(route_database("sys")) as query:
        query.execute("""
            SELECT fid, fdatetime, ftestnumber, fresulttype, freturnmsg
            FROM public.t_bas_unittestresult WHERE fcaseid = %s
            ORDER BY fdatetime DESC NULLS LAST, fid DESC LIMIT 1
        """, (case_id,))
        row = query.fetchone()
    return dict(row) if row else None


def workflow_model(code):
    with cursor(route_database("wfs")) as query:
        query.execute("""
            SELECT fid, fnumber, fname, fentrabill, fversion, fpublish,
                   COALESCE(fbpmnxmlid, 0) > 0 AS has_bpmn
            FROM public.t_wf_model WHERE fnumber = %s
        """, (code,))
        models = query.fetchall()
        if len(models) != 1:
            raise ValueError("平台流程模型编码没有唯一匹配")
        model = dict(models[0])
        query.execute("""
            SELECT fid, fentrabill, fversion, fenable, fversionstate
            FROM public.t_wf_procdef WHERE fmodelid = %s ORDER BY fversion DESC LIMIT 20
        """, (model["fid"],))
        model["definitions"] = [dict(row) for row in query.fetchall()]
    return model


def service_flow(code):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT fid, fnumber, fstatus, fenable, fversion, fis_released, finit_mode
            FROM public.t_isc_service_flow WHERE fnumber = %s
        """, (code,))
        flows = query.fetchall()
        if len(flows) != 1:
            raise ValueError("服务流程编码没有唯一匹配")
        flow = dict(flows[0])
        query.execute("""
            SELECT fname, ftype, fis_input_param, fis_output_param, fis_array
            FROM public.t_isc_service_flow_var WHERE fid = %s ORDER BY fseq
        """, (flow["fid"],))
        flow["parameters"] = [dict(row) for row in query.fetchall()]
        query.execute("""
            SELECT fcategory, falias FROM public.t_isc_service_flow_res WHERE fid = %s ORDER BY fseq
        """, (flow["fid"],))
        flow["resources"] = [dict(row) for row in query.fetchall()]
    return flow


def conversion_rule(rule_id):
    with cursor() as query:
        query.execute("""
            SELECT fid, fsourceentitynumber, ftargetentitynumber, fenabled, fversion, fdata
            FROM public.t_botp_convertrule WHERE fid = %s
        """, (rule_id,))
        rows = query.fetchall()
    if len(rows) != 1:
        raise ValueError("平台转换规则内码没有唯一匹配")
    rule = dict(rows[0])
    metadata = ElementTree.fromstring(rule.pop("fdata"))
    if (metadata.findtext("Id") != rule_id
            or metadata.findtext(".//SourceEntityNumber") != rule["fsourceentitynumber"]
            or metadata.findtext(".//TargetEntityNumber") != rule["ftargetentitynumber"]):
        raise ValueError("转换规则定义的内码或业务对象与所选环境的记录不一致")
    mappings = metadata.findall(".//FieldMapItem")
    rule["mapping_count"] = len(mappings)
    rule["field_pairs"] = [(node.findtext("SourceFieldKey"), node.findtext("TargetFieldKey")) for node in mappings
                           if node.findtext("SourceFieldKey") and node.findtext("TargetFieldKey")]
    return rule
