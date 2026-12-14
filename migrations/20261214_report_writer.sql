-- Apply atomically as the existing report table owner; no reader grants to writer.
BEGIN;
CREATE FUNCTION public.store_cost_tracker_report(p_date date,p_report text,p_source text)
RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog
AS $fn$
BEGIN
    IF p_source IS NULL OR p_source NOT IN ('scheduled','manual-test')
       OR p_date IS NULL OR p_date <> (now() AT TIME ZONE 'Europe/Istanbul')::date
       OR p_report IS NULL OR split_part(p_report,chr(10),1) <>
          'GitHub Cost Tracker — ' || p_date::text || ' — ' || p_source || ' — complete'
    THEN RAISE EXCEPTION 'invalid complete report'; END IF;
    INSERT INTO public.cost_tracker_reports AS existing (report_date,generated_at,report)
    VALUES (p_date,now(),p_report)
    ON CONFLICT (report_date) DO UPDATE
       SET generated_at=EXCLUDED.generated_at, report=EXCLUDED.report
       WHERE p_source='scheduled'
         AND split_part(existing.report,chr(10),1) =
             'GitHub Cost Tracker — ' || p_date::text || ' — manual-test — complete';
    RETURN FOUND;
END
$fn$;
REVOKE ALL ON FUNCTION public.store_cost_tracker_report(date,text,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.store_cost_tracker_report(date,text,text) TO cost_report_writer;
COMMIT;
