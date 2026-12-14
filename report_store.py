import os
from datetime import date

class ReportStoreError(RuntimeError):
    pass

def _connect(env_name):
    url=os.getenv(env_name,"")
    if not url:
        raise ReportStoreError(env_name+" is not configured")
    try:
        import psycopg
        return psycopg.connect(url,connect_timeout=10,sslmode="require")
    except ImportError as exc:
        raise ReportStoreError("psycopg is unavailable") from exc

def save_report(report_date,report,source="scheduled"):
    if source not in ("scheduled","manual-test"):
        raise ReportStoreError("unsupported report source")
    if isinstance(report_date,date):
        report_date=report_date.isoformat()
    with _connect("REPORT_DATABASE_WRITE_URL") as conn:
        # The write-only role may execute this narrowly scoped routine, not read reports.
        result=conn.execute(
            "SELECT public.store_cost_tracker_report(%s::date,%s::text,%s::text)",
            (report_date,report,source),
        ).fetchone()
        return bool(result[0])

def latest_report():
    with _connect("REPORT_DATABASE_READ_URL") as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT report_date,generated_at,report "
                "FROM cost_tracker_reports ORDER BY report_date DESC LIMIT 1"
            )
            row=cur.fetchone()
    if row is None:
        return None
    return {
        "report_date":row[0].isoformat(),
        "generated_at":row[1].isoformat(),
        "report":row[2],
    }

