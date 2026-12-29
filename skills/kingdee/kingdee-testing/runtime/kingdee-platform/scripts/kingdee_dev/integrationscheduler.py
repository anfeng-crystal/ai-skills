"""Read the DEV scheduler state for an individual data-integration trigger."""

from database import route_database, cursor


def scheduler_state(trigger):
    with cursor(route_database("eip")) as query:
        query.execute("""
            SELECT s.fid::text AS id, trim(s.fcron_expr) AS cron,
                   s.fvalidate_time::text AS first_eligible, s.fexpired_time::text AS expires,
                   trim(t.fis_valid) AS active, t.ftriggered_count AS triggered,
                   t.flast_triggered_time::text AS last_triggered, t.fnext_trigger_time::text AS next_trigger
            FROM public.t_isc_job_schedule AS s
            LEFT JOIN public.t_isc_job_schedule_t AS t ON t.fid = s.fid
            WHERE s.fjob_def_id = %s ORDER BY s.fid DESC LIMIT 20
        """, (trigger["id"],))
        schedules = [dict(row) for row in query]
        query.execute("""
            SELECT fid::text AS id, trim(fstate) AS state, fscheduled_time::text AS scheduled,
                   fstarted_time::text AS started, fend_time::text AS ended
            FROM public.t_isc_job_inst WHERE fjob_owner = %s AND ftype2 = 'CronJob'
            ORDER BY fscheduled_time DESC, fid DESC LIMIT 20
        """, (trigger["id"],))
        jobs = [dict(row) for row in query]
    return {"schedules": schedules, "jobs": jobs}


def execution_report(trigger, executions, show_scheduler):
    report = {"step": "data-integration-executions", "trigger": trigger["code"], "executions": executions}
    if show_scheduler:
        report["scheduler"] = scheduler_state(trigger)
    return report
