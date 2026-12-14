-- Isolated proof for actual schedule-triggered workflow runs; never stores billing data.
BEGIN;
CREATE TABLE IF NOT EXISTS public.cost_tracker_schedule_smoke (
    run_id bigint PRIMARY KEY,
    ref_name text NOT NULL CHECK (ref_name = 'refs/heads/main'),
    commit_sha text NOT NULL CHECK (commit_sha ~ '^[0-9a-f]{40}$'),
    event_name text NOT NULL CHECK (event_name = 'schedule'),
    cron_expression text NOT NULL CHECK (cron_expression = '*/5 * * * *'),
    recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE OR REPLACE FUNCTION public.record_cost_tracker_schedule_smoke(
    p_run_id bigint, p_ref_name text, p_commit_sha text, p_event_name text, p_cron_expression text
) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
AS $fn$
BEGIN
    IF p_run_id IS NULL OR p_run_id <= 0
       OR p_ref_name IS DISTINCT FROM 'refs/heads/main'
       OR p_commit_sha IS NULL OR p_commit_sha !~ '^[0-9a-f]{40}$'
       OR p_event_name IS DISTINCT FROM 'schedule'
       OR p_cron_expression IS DISTINCT FROM '*/5 * * * *'
    THEN RAISE EXCEPTION 'invalid scheduled smoke record'; END IF;
    INSERT INTO public.cost_tracker_schedule_smoke(run_id,ref_name,commit_sha,event_name,cron_expression)
    VALUES (p_run_id,p_ref_name,p_commit_sha,p_event_name,p_cron_expression)
    ON CONFLICT (run_id) DO NOTHING;
    RETURN FOUND;
END
$fn$;
REVOKE ALL ON FUNCTION public.record_cost_tracker_schedule_smoke(bigint,text,text,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.record_cost_tracker_schedule_smoke(bigint,text,text,text,text) TO cost_report_writer;
COMMIT;
