import datetime as dt
import os
import sys
import unittest
from unittest.mock import MagicMock, patch
from report_store import ReportStoreError, latest_report, save_report


class ReportStoreTests(unittest.TestCase):
    def test_missing_database_url_fails_closed(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ReportStoreError):
                latest_report()

    def test_save_upserts_report_by_date(self):
        driver = MagicMock()
        conn = MagicMock()
        driver.connect.return_value.__enter__.return_value = conn

        with patch.dict(
            os.environ,
            {"REPORT_DATABASE_URL": "postgresql://example/db"},
            clear=True,
        ), patch.dict(sys.modules, {"psycopg": driver}):
            save_report(dt.date(2026, 12, 14), "private report")

        driver.connect.assert_called_once_with(
            "postgresql://example/db",
            connect_timeout=10,
            sslmode="require",
        )

        sql, params = conn.execute.call_args.args
        self.assertIn("ON CONFLICT (report_date)", sql)
        self.assertEqual(params, ("2026-12-14", "private report"))

    def test_latest_report_reads_latest_row(self):
        driver = MagicMock()
        conn = MagicMock()
        cursor = MagicMock()

        driver.connect.return_value.__enter__.return_value = conn
        conn.cursor.return_value.__enter__.return_value = cursor

        cursor.fetchone.return_value = (
            dt.date(2026, 12, 14),
            dt.datetime(2026, 12, 14, 6, tzinfo=dt.timezone.utc),
            "report",
        )

        with patch.dict(
            os.environ,
            {"REPORT_DATABASE_URL": "postgresql://example/db"},
            clear=True,
        ), patch.dict(sys.modules, {"psycopg": driver}):
            value = latest_report()

        self.assertEqual(
            value,
            {
                "report_date": "2026-12-14",
                "generated_at": "2026-12-14T06:00:00+00:00",
                "report": "report",
            },
        )


if __name__ == "__main__":
    unittest.main()
