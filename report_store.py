import os
from datetime import date

class ReportStoreError(RuntimeError):
    pass

def _connect():
    url=os.getenv("REPORT_DATABASE_URL","")
    if not url:
        raise ReportStoreError("REPORT_DATABASE_URL is not configured")
    try:
        import psycopg
        return psycopg.connect(url,connect_timeout=10,sslmode="require")
    except ImportError as exc:
        raise ReportStoreError("psycopg is unavailable") from exc

def save_report(report_date,report):
    if isinstance(report_date,date):
        report_date=report_date.isoformat()
    with _connect() as conn:
        conn.execute(
            "INSERT INTO cost_tracker_reports (report_date,generated_at,report) "
            "VALUES (%s,now(),%s) "
            "ON CONFLICT (report_date) DO UPDATE SET generated_at=EXCLUDED.generated_at, report=EXCLUDED.report",
            (report_date,report),
        )

def latest_report():
    with _connect() as conn:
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
