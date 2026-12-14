import datetime as dt
import os
import unittest
from decimal import Decimal
from unittest.mock import patch
from tracker import (
    ACCOUNTS, Error, billing, cost, month_starts, periods, midnight,
    summarize_usage, billing_rows, main, UTC
)

class CostTests(unittest.TestCase):
    def job(self,**kw):
        return dict(dict(status="completed",conclusion="success",labels=["ubuntu-latest"],runner_name="GitHub Actions 42",runner_group_name="GitHub Actions",started_at="2026-11-27T00:00:00Z",completed_at="2026-11-27T00:01:01Z"),**kw)
    def test_round(self): self.assertEqual(cost(self.job()),Decimal("0.012"))
    def test_windows(self): self.assertEqual(cost(self.job(labels=["windows-latest"])),Decimal("0.020"))
    def test_unknown(self): self.assertIsNone(cost(self.job(labels=["self-hosted","linux"])))
    def test_skipped(self): self.assertIsNone(cost(self.job(conclusion="skipped")))
    def test_periods(self): self.assertEqual(len(periods(dt.date(2026,6,1))),3)
    def test_tz(self): self.assertEqual(midnight(dt.date(2026,11,28)),dt.datetime(2026,11,27,21,tzinfo=UTC))
    def test_billing_net_compatibility(self):
        class Mock:
            def get(self,*a,**kw): return {"usageItems":[{"product":"Actions","netAmount":"1.50"},{"product":"Packages","netAmount":"9"}]}
        self.assertEqual(billing(Mock(),"x",dt.date(2026,11,28)),Decimal("1.50"))

class BillingReportTests(unittest.TestCase):
    def setUp(self):
        self.repos=[{"full_name":"emirhankaya985-cloud/public-r","name":"public-r","private":False},
                    {"full_name":"emirhankaya985-cloud/private-r","name":"private-r","private":True}]
        self.rows=[
            {"id":"a","date":"2026-12-13","product":"Actions","grossAmount":"1.20","discountAmount":"0.20","netAmount":"1.00","quantity":"10","unitType":"minutes","repositoryName":"emirhankaya985-cloud/public-r"},
            {"id":"a","date":"2026-12-13","product":"Actions","grossAmount":"1.20","discountAmount":"0.20","netAmount":"1.00","quantity":"10","unitType":"minutes","repositoryName":"emirhankaya985-cloud/public-r"},
            {"id":"b","date":"2026-12-12","product":"Actions","grossAmount":"2.00","discountAmount":"1.00","netAmount":"1.00","quantity":"20","unitType":"minutes","repositoryName":"private-r"},
            {"id":"c","date":"2026-12-13","product":"Packages","grossAmount":"5","discountAmount":"0","netAmount":"5","quantity":"1","unitType":"GB","repositoryName":"private-r"},
        ]
    def test_month_window_request_is_exactly_24_calendar_slices(self):
        self.assertEqual(len(month_starts(dt.date(2026,12,14))),24)
        class APIStub:
            def __init__(self): self.calls=[]
            def get(self,path,**params):
                self.calls.append((path,params))
                return {"usageItems":[]}
        api=APIStub()
        billing_rows(api,"owner",dt.date(2026,12,14))
        self.assertEqual(len(api.calls),24)
        self.assertEqual(len({(x[1]["year"],x[1]["month"]) for x in api.calls}),24)
    def test_actions_rows_deduplicated_by_stable_id_and_repo_visibility(self):
        result=summarize_usage(self.rows,"emirhankaya985-cloud",self.repos,dt.date(2026,12,1),dt.date(2026,12,14))
        self.assertEqual(result["rows"],2)
        self.assertEqual(result["grossAmount"],Decimal("3.20"))
        self.assertEqual(result["discountAmount"],Decimal("1.20"))
        self.assertEqual(result["netAmount"],Decimal("2.00"))
        self.assertEqual(result["quantity"]["minutes"],Decimal("30"))
        self.assertEqual(result["repositories"]["emirhankaya985-cloud/public-r"]["visibility"],"public")
        self.assertEqual(result["repositories"]["emirhankaya985-cloud/private-r"]["visibility"],"private")
    def test_overlapping_windows_are_derived_without_adding_them(self):
        daily=summarize_usage(self.rows,"emirhankaya985-cloud",self.repos,dt.date(2026,12,13),dt.date(2026,12,14))
        weekly=summarize_usage(self.rows,"emirhankaya985-cloud",self.repos,dt.date(2026,12,7),dt.date(2026,12,14))
        self.assertEqual(daily["netAmount"],Decimal("1.00"))
        self.assertEqual(weekly["netAmount"],Decimal("2.00"))
    def test_missing_account_does_not_become_zero(self):
        with patch.dict(os.environ,{},clear=True):
            from tracker import build_billing_report
            result=build_billing_report(dt.date(2026,12,14))
        self.assertEqual(result["status"],"incomplete")
        for suffix,_ in ACCOUNTS:
            self.assertEqual(result["accounts"][suffix]["status"],"unavailable")
            self.assertNotIn("netAmount",result["accounts"][suffix])
    def test_scheduled_persists_private_text_and_never_sends_telegram(self):
        good={"report_date":"2026-12-14","source":"scheduled","status":"complete","accounts":{},"finalized_invoice":"Not available"}
        with patch.dict(os.environ,{"GITHUB_EVENT_NAME":"schedule","TRACKER_MODE":"report","TELEGRAM_BOT_TOKEN":"123:fake","TELEGRAM_CHAT_ID":"123"},clear=True), patch("tracker.build_billing_report",return_value=good), patch("tracker.save_report") as save, patch("tracker.send") as send, patch("builtins.print"):
            main()
        save.assert_called_once()
        self.assertEqual(save.call_args.kwargs,{"source":"scheduled"})
        send.assert_not_called()
    def test_incomplete_scheduled_report_is_not_saved(self):
        partial={"report_date":"2026-12-14","source":"scheduled","status":"incomplete","accounts":{},"finalized_invoice":"Not available"}
        with patch.dict(os.environ,{"GITHUB_EVENT_NAME":"schedule","TRACKER_MODE":"report"},clear=True), patch("tracker.build_billing_report",return_value=partial), patch("tracker.save_report") as save, patch("builtins.print"):
            with self.assertRaises(Error): main()
        save.assert_not_called()
    def test_manual_report_persists_only_as_test_and_never_sends(self):
        good={"report_date":"2026-12-14","source":"manual","status":"complete","accounts":{},"finalized_invoice":"Not available"}
        with patch.dict(os.environ,{"GITHUB_EVENT_NAME":"workflow_dispatch","TRACKER_MODE":"report"},clear=True), patch("tracker.build_billing_report",return_value=good), patch("tracker.save_report") as save, patch("tracker.send") as send, patch("builtins.print"):
            main()
        save.assert_called_once()
        self.assertEqual(save.call_args.kwargs,{"source":"manual-test"})
        self.assertIn(" — manual-test — complete",save.call_args.args[1])
        send.assert_not_called()

