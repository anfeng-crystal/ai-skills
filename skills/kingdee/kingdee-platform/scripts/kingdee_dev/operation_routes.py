"""Load the operation registry used by DEV form and list toolbar dispatch."""
import json
import re

from database import cursor


NATIVE_OWNERS = {
    "bd_ksql_query_function", "bos_importentry_template", "bos_importtemplate", "bos_manageprinttpl", "ide_unit_test",
    "isc_apic_by_sf", "isc_apic_for_external_api", "isc_apic_mservice", "isc_apic_script", "isc_apic_webapi",
    "isc_data_copy", "isc_data_copy_trigger", "isc_data_mapping", "isc_data_ts_log",
    "isc_database_link", "isc_dts_imp", "isc_integration_schema", "isc_mapping_data", "isc_metadata_schema",
    "isc_res_history", "isc_schema_category", "isc_service_flow", "isc_service_flow_editor", "isc_value_conver_rule",
    "isc_value_convert_cache", "sch_schedule",
}

NATIVE_CHILDREN = {
    "bd_ksql_result_grid", "bos_copyprinttpl", "bos_devp_asynimportpage", "bos_devp_exportsource",
    "bos_devp_importpage", "bos_devp_importpagemsg", "bos_devportal_bizapplist", "bos_devportal_bizpagelist", "bos_exportdataprogress",
    "bos_importing", "bos_importstart", "bos_printpreview", "bos_selecttemplate", "bos_templatetreelistf7",
    "bos_treelistf7", "bos_usertreelistf7", "bos_user", "bos_entityobject", "ide_largertextedit", "ide_unit_test_detail", "isc_api_test",
    "isc_biz_message", "isc_common_scriptv2", "isc_data_source", "isc_database_link_chose", "isc_database_link_webapi",
    "isc_dc_guide", "isc_data_copy_guide", "isc_trigger_guide", "isc_diff_comp", "isc_export_progress", "isc_job_executor", "isc_script_editorv2",
    "isc_sf_manual_params", "isc_sql_editor", "isc_swagger_oper_select", "isc_val_conver_rule_test", "isc_webapi_test",
    "isc_type_simple_value", "isc_type_complex_value", "isc_type_enum", "sch_detecttask",
    "sch_taskdefine", "wf_model",
}
METADATA_PORTAL_FORMS = {
    "bos_devportal_bizapplist", "bos_devportal_bizpagelist", "bos_devp_exportsource",
    "bos_devp_importpage", "bos_devp_asynimportpage", "bos_devp_importpagemsg",
}
IDENTIFIER = re.compile(r"[A-Za-z0-9_]+")
DEFAULT_LIST = "bos_templatetreelist"


def list_routes(entities, menus):
    routes = {code: {"app": app, "form": DEFAULT_LIST, "entity": code}
              for code, (app, _) in entities.items()}
    configured = {}
    for row in menus:
        code = row["fnumber"]
        if code not in entities or row["fappid"] != entities[code][1]:
            continue
        try:
            params = json.loads((row["fparams"] or "").strip() or "{}")
        except ValueError:
            raise ValueError(f"列表菜单 {code} 的打开参数格式无效") from None
        if not isinstance(params, dict):
            raise ValueError(f"列表菜单 {code} 的打开参数不是对象")
        form, entity = params.get("formId") or DEFAULT_LIST, params.get("billFormId") or code
        if not isinstance(form, str) or not IDENTIFIER.fullmatch(form) or entity != code:
            raise ValueError(f"列表菜单 {code} 的表单或业务实体绑定不一致")
        configured.setdefault(code, set()).add(form)
    for code, forms in configured.items():
        if len(forms) != 1:
            raise ValueError(f"列表菜单 {code} 的表单路由不唯一")
        routes[code]["form"] = next(iter(forms))
    return routes


def read_entity_bindings(query, owners):
    query.execute("""
        SELECT fnumber, fdata FROM public.t_meta_entity
        WHERE ftype=11 AND fkey=fnumber AND fnumber=ANY(%s)
    """, (sorted(owners),))
    entities = {}
    for row in query.fetchall():
        meta = json.loads(row["fdata"])
        app = meta.get("AppId")
        if isinstance(app, str) and IDENTIFIER.fullmatch(app):
            code = row["fnumber"]
            value = (app, meta.get("BizAppNumber"))
            if code in entities and entities[code] != value:
                raise ValueError(f"业务实体 {code} 的运行期应用路由不唯一")
            entities[code] = value
    query.execute("""
        SELECT DISTINCT trim(fformid) AS fnumber, fappid, fparams FROM public.t_meta_menuruntime
        WHERE fparamtype='ListShowParameter' AND trim(fformid)=ANY(%s)
    """, (sorted(owners),))
    return list_routes(entities, query.fetchall())


def toolbar_bindings(node, bindings, control=None):
    if isinstance(node, list):
        for item in node:
            toolbar_bindings(item, bindings, control)
        return
    if not isinstance(node, dict):
        return
    key = node.get("id") or node.get("key")
    if node.get("type") in {"toolbar", "advcontoolbar"} and isinstance(key, str):
        control = "toolbarap" if key == "_toolbar_" else key
    if control and isinstance(key, str) and (node.get("type") in {"baritem", "advbaritem"} or "operationKey" in node):
        operation = node.get("opk", node.get("operationKey"))
        if operation is None or isinstance(operation, str):
            operation = (operation or "").lower()
            operations = bindings.setdefault(control, {}).setdefault(key, [])
            if operation not in operations:
                operations.append(operation)
    for child in node.values():
        if isinstance(child, (dict, list)):
            toolbar_bindings(child, bindings, control)


def read_operation_routes(context, *, owners=None):
    entries = [context]
    menu_entries = context.get("entries")
    if isinstance(menu_entries, list):
        entries.extend(row for row in menu_entries if isinstance(row, dict))
    selected = {row[key] for row in entries for key in ("form", "entity", "bill", "resource")
                if isinstance(row.get(key), str)}
    owners = (NATIVE_OWNERS | NATIVE_CHILDREN if owners is None else owners) | selected
    with cursor() as query:
        query.execute("""
            SELECT fnumber, fkey, fdata FROM public.t_meta_entity
            WHERE ftype = 13 AND fnumber = ANY(%s) ORDER BY fnumber, fkey
        """, (sorted(owners),))
        rows = query.fetchall()
        query.execute("""
            SELECT fnumber, ftype, fdata FROM public.t_meta_form
            WHERE fnumber = ANY(%s) AND (ftype = 5 OR (ftype = 8 AND fkey = 'ToolBar'))
        """, (sorted(owners),))
        toolbars = query.fetchall()
        bindings = read_entity_bindings(query, owners)
    routes = {owner: {"operations": {}, "form": {}, "list": {}} for owner in sorted(owners)}
    for row in rows:
        operation = json.loads(row["fdata"])
        if operation.get("key") != row["fkey"]:
            continue
        registered = routes[row["fnumber"]]["operations"]
        key = row["fkey"].lower()
        if key in registered:
            raise ValueError(f"DEV 运行期操作 {row['fnumber']}.{key} 的登记不唯一")
        implementation = operation.get("type")
        registered[key] = isinstance(implementation, str) and bool(implementation.strip())
    for row in toolbars:
        view = "list" if row["ftype"] == 8 else "form"
        toolbar_bindings(json.loads(row["fdata"]), routes[row["fnumber"]][view])
    for owner, binding in bindings.items():
        routes[owner]["binding"] = binding
    return routes
