"""Private PostgreSQL storage for successful scheduled reports only."""
import datetime as dt
import os

def connect():
    url = os.getenv("REPORT_DATABASE_URL", "")
    if not url:
        raise RuntimeError("Scheduled report storage is not configured")
    import psycopg
    return psycopg.connect(url, connect_timeout=10, sslmode="require")

def save_report(day, body, run_id, attempt, sha):
    if not run_id.isdigit() or not attempt.isdigit() or not sha:
        raise ValueError("Missing scheduled run identity")
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""CREATE TABLE IF NOT EXISTS cost_tracker_reports (
                report_date date PRIMARY KEY,
                generated_at timestamptz NOT NULL,
                run_id text NOT NULL,
                run_attempt integer NOT NULL,
                commit_sha text NOT NULL,
                body text NOT NULL
            )""")
            cur.execute("""INSERT INTO cost_tracker_reports
                (report_date, generated_at, run_id, run_attempt, commit_sha, body)
                VALUES (%s, NOW(), %s, %s, %s, %s)
                ON CONFLICT (report_date) DO UPDATE SET
                  generated_at=EXCLUDED.generated_at, run_id=EXCLUDED.run_id,
                  run_attempt=EXCLUDED.run_attempt, commit_sha=EXCLUDED.commit_sha,
                  body=EXCLUDED.body
                WHERE (cost_tracker_reports.run_id::numeric, cost_tracker_reports.run_attempt)
                   <= (EXCLUDED.run_id::numeric, EXCLUDED.run_attempt)""",
                (day, run_id, int(attempt), sha, body))
            if cur.rowcount != 1:
                raise RuntimeError("Newer report already stored")

def latest_report():
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT report_date, generated_at, run_id, run_attempt, commit_sha, body
                FROM cost_tracker_reports ORDER BY report_date DESC LIMIT 1""")
            return cur.fetchone()
