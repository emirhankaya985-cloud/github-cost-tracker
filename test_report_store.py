import datetime as dt
import os
import sys
import unittest
from unittest.mock import MagicMock, patch
from report_store import ReportStoreError, latest_report, save_report

class ReportStoreTests(unittest.TestCase):
    def test_missing_read_url_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ReportStoreError): latest_report()

    def test_writer_uses_only_write_url_and_restricted_routine(self):
        driver=MagicMock()
        conn=MagicMock()
        driver.connect.return_value.__enter__.return_value=conn
        with patch.dict(os.environ, {"REPORT_DATABASE_WRITE_URL":"postgresql://writer/db","REPORT_DATABASE_READ_URL":"postgresql://reader/db"}, clear=True), patch.dict(sys.modules, {"psycopg":driver}):
            conn.execute.return_value.fetchone.return_value=(True,)
            self.assertTrue(save_report(dt.date(2026,12,14),"private report"))
        driver.connect.assert_called_once_with("postgresql://writer/db",connect_timeout=10,sslmode="require")
        sql,params=conn.execute.call_args.args
        self.assertEqual(sql,"SELECT public.store_cost_tracker_report(%s::date,%s::text,%s::text)")
        self.assertEqual(params,("2026-12-14","private report","scheduled"))

    def test_writer_refuses_manual_rows(self):
        with patch.dict(os.environ, {"REPORT_DATABASE_WRITE_URL":"postgresql://writer/db"}):
            with self.assertRaises(ReportStoreError): save_report("2026-12-14","manual",source="manual")

    def test_manual_test_uses_same_restricted_routine_and_handles_existing_report(self):
        driver=MagicMock()
        conn=MagicMock()
        driver.connect.return_value.__enter__.return_value=conn
        conn.execute.return_value.fetchone.return_value=(False,)
        with patch.dict(os.environ, {"REPORT_DATABASE_WRITE_URL":"postgresql://writer/db"}, clear=True), patch.dict(sys.modules, {"psycopg":driver}):
            self.assertFalse(save_report("2026-12-14","test",source="manual-test"))
        self.assertEqual(conn.execute.call_args.args[1],("2026-12-14","test","manual-test"))

    def test_reader_uses_only_read_url(self):
        driver=MagicMock()
        conn=MagicMock()
        cursor=MagicMock()
        driver.connect.return_value.__enter__.return_value=conn
        conn.cursor.return_value.__enter__.return_value=cursor
        cursor.fetchone.return_value=(dt.date(2026,12,14),dt.datetime(2026,12,14,tzinfo=dt.timezone.utc),"scheduled")
        with patch.dict(os.environ, {"REPORT_DATABASE_WRITE_URL":"postgresql://writer/db","REPORT_DATABASE_READ_URL":"postgresql://reader/db"}, clear=True), patch.dict(sys.modules, {"psycopg":driver}):
            result=latest_report()
        driver.connect.assert_called_once_with("postgresql://reader/db",connect_timeout=10,sslmode="require")
        self.assertEqual(result["report"],"scheduled")

