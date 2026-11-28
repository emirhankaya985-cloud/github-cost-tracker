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
