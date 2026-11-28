import unittest, os, base64
from unittest.mock import patch
from decimal import Decimal
from dashboard import aggregate, change, previous, authorized, application, months
def sample(**kw):
    return dict(dict(date="2026-11-01",product="Actions",sku="Linux",quantity=10,unitType="minutes",grossAmount="10.01",discountAmount="9.01",netAmount="1",repositoryName="owner/repo"),**kw)
class DashboardTests(unittest.TestCase):
    def test_aggregate(self):
        a=aggregate([sample(),sample(grossAmount="2.00",discountAmount="2.00",netAmount="0")],"owner",2026,11)
        self.assertEqual(a["total"]["grossAmount"],Decimal("12.01"))
        self.assertEqual(a["repos"]["repo"]["netAmount"],Decimal("1"))
    def test_product(self):
        a=aggregate([sample(product="Codespaces")],"owner",2026,11)
        self.assertEqual(a["total"]["grossAmount"],0)
        self.assertIn("Codespaces",a["products"])
    def test_bad_date(self):
        with self.assertRaises(ValueError): aggregate([sample(date="2026-10-01")],"owner",2026,11)
    def test_missing_amount(self):
        r=sample(); del r["netAmount"]
        with self.assertRaises(KeyError): aggregate([r],"owner",2026,11)
    def test_change(self):
        self.assertEqual(change(Decimal("130"),Decimal("37.52")),"+246.5%")
        self.assertEqual(change(Decimal(1),Decimal(0)),"Yeni kullanım")
    def test_previous(self): self.assertEqual(previous(2026,1),(2025,12))
    def test_months(self): self.assertEqual(months(2026,1,2),[(2026,1),(2025,12)])
    def test_unauth_no_api(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30}),patch("dashboard.fetch_month") as f:
            result=[]
            application({"PATH_INFO":"/","REQUEST_METHOD":"GET"},lambda s,h:result.append(s))
            self.assertEqual(result,["401 Unauthorized"]); f.assert_not_called()
    def test_health_no_api(self):
        with patch("dashboard.fetch_month") as f:
            result=[]
            application({"PATH_INFO":"/health"},lambda s,h:result.append(s))
            self.assertEqual(result,["200 OK"]); f.assert_not_called()
    def test_auth(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30}):
            self.assertTrue(authorized({"HTTP_AUTHORIZATION":"Basic "+base64.b64encode(("owner:"+"x"*30).encode()).decode()}))
    def test_authenticated_render(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30}),patch("dashboard.fetch_month",return_value=([],None,False)):
            status=[]
            body=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","QUERY_STRING":"month=2025-11","HTTP_AUTHORIZATION":"Basic "+base64.b64encode(("owner:"+"x"*30).encode()).decode()},lambda s,h:status.append(s))
            self.assertEqual(status,["200 OK"]); self.assertIn(b"GitHub Cost Tracker",body[0])


    def test_snapshot_never_calls_github(self):
        import json
        fixture={"2025-11":{"gross":"10","discount":"10","net":"0","compute":"1","storage":"0.1","repos":{"sample":"10"}}}
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30,"DASHBOARD_MODE":"snapshot","BILLING_SNAPSHOT":json.dumps(fixture)}),patch("dashboard.fetch_month") as f:
            status=[]
            result=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","HTTP_AUTHORIZATION":"Basic "+base64.b64encode(("owner:"+"x"*30).encode()).decode()},lambda s,h:status.append(s))
            self.assertEqual(status,["200 OK"])
            self.assertIn(b"sample",result[0])
            f.assert_not_called()
