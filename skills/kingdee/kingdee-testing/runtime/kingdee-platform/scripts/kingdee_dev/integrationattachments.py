"""Read scoped DEV attachment info and verify native attachment mappings."""

from database import route_database, cursor


def plan_readback_matches(plan, expected, target_id):
    if not plan or any(plan[key] != value for key, value in expected.items() if key != "mappings"):
        return False
    configured = expected["mappings"]
    if plan["mappings"] == configured:
        return True
    if expected.get("supports_file_copy") is not True:
        return False

    # The editor may append a $file_list row for an attachment panel after save.
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT trim(fname) || '.id' AS target FROM public.t_isc_dataproperty
            WHERE fid = %s AND trim(fdata_schema) IN ('bos_attachment', 'bd_attachment')
        """, (target_id,))
        panels = {row["target"] for row in query}

    business_rows = []
    for row in plan["mappings"]:
        target = row["target"]
        native_row = {"source": "$file_list.tarAttachId", "target": target,
                      "fixed": "", "candidate": False, "rule": ""}
        if target in panels and row == native_row and row not in configured:
            panels.remove(target)
        else:
            business_rows.append(row)
    return business_rows == configured


def attachment_info(query, trigger, args):
    query.execute("""
        WITH scoped AS (
            SELECT DISTINCT CASE
                WHEN trim(fattachid) ~ '^[0-9]{1,19}$'
                     AND (length(trim(fattachid)) < 19 OR trim(fattachid) COLLATE "C" <= '9223372036854775807')
                THEN trim(fattachid)::bigint END AS id
            FROM public.t_isc_attach_log
            WHERE ftask = %s AND ftrigger = %s AND fschema = %s
              AND (%s::text IS NULL OR trim(fattachid) = %s)
        )
        SELECT a.fid::text AS id, trim(a.fsrc_oid) AS source_id,
               nullif(trim(a.fsrc_number), '') AS source_number, a.ffile_name AS name,
               trim(a.ffile_type) AS type, a.fbytes AS bytes, trim(a.fstate) AS state,
               substring(trim(a.fmd5_code) from '^[0-9a-fA-F]{32}$') AS md5,
               a.fsrc_att_create_time::text AS source_created, a.fupdated_time::text AS updated,
               coalesce(trim(a.ftar_attach), '') <> '' AS target_present
        FROM scoped JOIN public.t_isc_attachment a ON a.fid = scoped.id
        WHERE (%s::text IS NULL OR a.ffile_name = %s)
          AND (%s::text IS NULL OR trim(a.fsrc_number) = %s)
          AND (%s::text IS NULL OR trim(a.fsrc_oid) = %s)
        ORDER BY a.fid DESC LIMIT %s OFFSET %s
    """, (args.execution, trigger["id"], trigger["plan_id"], args.attachment_id, args.attachment_id,
          args.name, args.name, args.source_number, args.source_number, args.source_id, args.source_id,
          args.limit + 1, args.offset))
    rows = [dict(row) for row in query]
    return {"step": "data-integration-execution-attachments", "attachments": rows[:args.limit],
            "has_more": len(rows) > args.limit}
