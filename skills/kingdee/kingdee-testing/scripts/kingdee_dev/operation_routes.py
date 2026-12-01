"""Load the operation registry used by DEV form and list toolbar dispatch."""
import json

from database import cursor


NATIVE_OWNERS = {
    "bd_ksql_query_function", "bos_importentry_template", "bos_importtemplate", "bos_manageprinttpl", "ide_unit_test",
    "isc_apic_script", "isc_apic_webapi", "isc_data_copy", "isc_data_copy_trigger", "isc_data_mapping", "isc_data_ts_log",
    "isc_database_link", "isc_dts_imp", "isc_integration_schema", "isc_mapping_data", "isc_metadata_schema",
    "isc_res_history", "isc_schema_category", "isc_service_flow", "isc_service_flow_editor", "isc_value_conver_rule",
    "isc_value_convert_cache", "sch_schedule",
}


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


def read_operation_routes(context):
    owners = NATIVE_OWNERS | {context[key] for key in ("form", "entity") if isinstance(context.get(key), str)}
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
    return routes
