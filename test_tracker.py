import unittest, datetime as dt
from decimal import Decimal
from tracker import cost, periods, midnight, UTC, billing
class Tests(unittest.TestCase):
    def job(self,**kw):
        return dict(dict(status="completed",conclusion="success",labels=["ubuntu-latest"],runner_name="GitHub Actions 42",runner_group_name="GitHub Actions",started_at="2026-11-27T00:00:00Z",completed_at="2026-11-27T00:01:01Z"),**kw)
    def test_round(self): self.assertEqual(cost(self.job()),Decimal("0.012"))
    def test_windows(self): self.assertEqual(cost(self.job(labels=["windows-latest"])),Decimal("0.020"))
    def test_unknown(self): self.assertIsNone(cost(self.job(labels=["self-hosted","linux"])))
    def test_host(self): self.assertIsNone(cost(self.job(runner_name="custom")))
    def test_skipped(self): self.assertIsNone(cost(self.job(conclusion="skipped")))
    def test_pending(self): self.assertIsNone(cost(self.job(status="in_progress")))
    def test_negative(self): self.assertIsNone(cost(self.job(completed_at="2026-11-26T00:00:00Z")))
    def test_periods(self): self.assertEqual(len(periods(dt.date(2026,6,1))),3)
    def test_tz(self): self.assertEqual(midnight(dt.date(2026,11,28)),dt.datetime(2026,11,27,21,tzinfo=UTC))
    def test_billing(self):
        class Mock:
            def get(self,*a,**kw): return {"usageItems":[{"product":"Actions","netAmount":"1.50"},{"product":"Packages","netAmount":"9"}]}
        self.assertEqual(billing(Mock(),"x",dt.date(2026,11,28)),Decimal("1.50"))
    def test_missing_billing(self):
        class Mock:
            def get(self,*a,**kw): raise ValueError()
        self.assertIsNone(billing(Mock(),"x",dt.date(2026,11,28)))


class TelegramOptionalTests(unittest.TestCase):
    def test_no_credentials(self):
        from unittest.mock import patch
        from tracker import telegram_configured
        import os
        with patch.dict(os.environ, {}, clear=True):
            self.assertFalse(telegram_configured())
    def test_partial_credentials(self):
        from unittest.mock import patch
        from tracker import telegram_configured, Error
        import os
        with patch.dict(os.environ, {'TELEGRAM_CHAT_ID':'123'}, clear=True):
            with self.assertRaises(Error): telegram_configured()
    def test_no_telegram_scheduled_full_report(self):
        from unittest.mock import patch, MagicMock
        from tracker import main
        import os
        with patch.dict(os.environ, {'GH_TOKEN_985':'test','GH_TOKEN_AFK':'test','TRACKER_MODE':'report','GITHUB_EVENT_NAME':'schedule','GITHUB_RUN_ID':'123','GITHUB_RUN_ATTEMPT':'1','GITHUB_SHA':'abc'}, clear=True), patch('tracker.API'), patch('tracker.discover', return_value=([{'full_name':'test/repo','private':True}],True)), patch('tracker.billing',return_value=Decimal('0')), patch('tracker.send') as send, patch('tracker.scan',return_value=(0,0,0,0,0,0,0,1,0)) as scan, patch('tracker.save_report') as save:
            main()
            send.assert_not_called()
            self.assertGreaterEqual(scan.call_count,2)
            save.assert_called_once()
            self.assertIn("emirhankaya-AFK",save.call_args.args[1])
            self.assertIn("emirhankaya985-cloud",save.call_args.args[1])
            self.assertEqual(save.call_args.args[2:],("123","1","abc"))
    def test_verify_ignores_any_telegram_configuration(self):
        from unittest.mock import patch
        from tracker import main
        import os
        for telegram in (
            {'TELEGRAM_CHAT_ID':'123'},
            {'TELEGRAM_CHAT_ID':'123','TELEGRAM_BOT_TOKEN':'123:fake'},
        ):
            with self.subTest(configured=len(telegram)), patch.dict(os.environ, {'GH_TOKEN_985':'fake-985','GH_TOKEN_AFK':'fake-afk','TRACKER_MODE':'verify',**telegram}, clear=True), patch('tracker.API'), patch('tracker.discover', return_value=([{'full_name':'test/repo','private':True}],True)), patch('tracker.billing',return_value=Decimal('1.23')) as bill, patch('tracker.send') as send, patch('tracker.scan') as scan, patch('builtins.print') as log:
                main()
                self.assertEqual(bill.call_count,2)
                send.assert_not_called()
                scan.assert_not_called()
                log.assert_called_once_with("Both accounts verified; private details not logged. No notification sent.")
    def test_explicit_report_retains_optional_telegram_delivery(self):
        from unittest.mock import patch
        from tracker import main
        import os
        with patch.dict(os.environ, {'GH_TOKEN_985':'fake-985','GH_TOKEN_AFK':'fake-afk','TRACKER_MODE':'report','TELEGRAM_CHAT_ID':'123','TELEGRAM_BOT_TOKEN':'123:fake'}, clear=True), patch('tracker.API'), patch('tracker.discover', return_value=([{'full_name':'test/repo','private':True}],True)), patch('tracker.billing',return_value=Decimal('0')), patch('tracker.send') as send, patch('tracker.scan',return_value=(0,0,0,0,0,0,0,1,0)) as scan:
            main()
            send.assert_called_once()
            self.assertGreaterEqual(scan.call_count,2)
    def test_missing_afk_fails(self):
        from unittest.mock import patch
        from tracker import main, Error
        import os
        with patch.dict(os.environ, {'GH_TOKEN_985':'test'}, clear=True), patch('tracker.API'), patch('tracker.discover',return_value=([{'full_name':'test/repo','private':True}],True)), patch('tracker.billing',return_value=Decimal('0')):
            with self.assertRaises(Error): main()

    def test_scheduled_storage_failure_propagates(self):
        from unittest.mock import patch
        from tracker import main
        import os
        with patch.dict(os.environ, {'GH_TOKEN_985':'test','GH_TOKEN_AFK':'test','TRACKER_MODE':'report','GITHUB_EVENT_NAME':'schedule'}, clear=True), patch('tracker.API'), patch('tracker.discover',return_value=([{'full_name':'test/repo','private':True}],True)), patch('tracker.billing',return_value=Decimal('0')), patch('tracker.scan',return_value=(0,0,0,0,0,0,0,1,0)), patch('tracker.save_report',side_effect=RuntimeError('storage unavailable')):
            with self.assertRaises(RuntimeError): main()
