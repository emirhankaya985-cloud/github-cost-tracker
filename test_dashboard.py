import unittest, os, base64
from unittest.mock import patch
from decimal import Decimal
from dashboard import aggregate, change, previous, authorized, application, months, issue_session, COOKIE, FAILURES
from io import BytesIO
from urllib.parse import urlencode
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
            self.assertEqual(result,["200 OK"]); f.assert_not_called()
    def test_health_no_api(self):
        with patch("dashboard.fetch_month") as f:
            result=[]
            application({"PATH_INFO":"/health"},lambda s,h:result.append(s))
            self.assertEqual(result,["200 OK"]); f.assert_not_called()
    def test_auth(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30}):
            self.assertTrue(authorized({"HTTP_COOKIE":COOKIE+"="+issue_session()}))
    def test_authenticated_render(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30}),patch("dashboard.fetch_month",return_value=([],None,False)):
            status=[]
            body=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","QUERY_STRING":"month=2025-11","HTTP_COOKIE":COOKIE+"="+issue_session()},lambda s,h:status.append(s))
            self.assertEqual(status,["200 OK"]); self.assertIn(b"GitHub Cost Tracker",body[0])


    def test_authenticated_both_account_refresh_uses_billing_api(self):
        from dashboard import ACCOUNTS, CACHE
        owners=dict(ACCOUNTS)
        class FakeAPI:
            def __init__(self, token):
                self.owner=owners[token]
            def get(self,path,**params):
                if path == "/user":
                    return {"login":self.owner}
                if path != "/users/"+self.owner+"/settings/billing/usage":
                    raise AssertionError(path)
                return {"usageItems":[sample(date=f"{params['year']}-{params['month']:02d}-01",repositoryName=self.owner+"/repo")]}
        env={"DASHBOARD_PASSWORD":"x"*30,"DASHBOARD_MODE":"live","GH_TOKEN_985":"985","GH_TOKEN_AFK":"AFK"}
        with patch.dict(os.environ,env,clear=True),patch("dashboard.API",FakeAPI),patch.dict(CACHE,{},clear=True):
            status=[]
            body=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","QUERY_STRING":"account=both&month=2026-11&refresh=1","HTTP_COOKIE":COOKIE+"="+issue_session()},lambda s,h:status.append(s))[0].decode()
            self.assertEqual(status,["200 OK"])
            self.assertIn("İki hesap net",body)
            self.assertNotIn("İki hesap toplamı eksik",body)
            self.assertTrue(all(owner in body for owner in owners.values()))
            self.assertEqual(set(CACHE),{(suffix,2026,m) for suffix in owners for m in (10,11)})

    def test_snapshot_never_calls_github(self):
        import json
        fixture={"2025-11":{"gross":"10","discount":"10","net":"0","compute":"1","storage":"0.1","repos":{"sample":"10"}}}
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30,"DASHBOARD_MODE":"snapshot","BILLING_SNAPSHOT":json.dumps(fixture)}),patch("dashboard.fetch_month") as f:
            status=[]
            result=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","HTTP_COOKIE":COOKIE+"="+issue_session()},lambda s,h:status.append(s))
            self.assertEqual(status,["200 OK"])
            self.assertIn(b"sample",result[0])
            f.assert_not_called()

    def test_login_and_logout(self):
        FAILURES.clear()
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*18}),patch("dashboard.fetch_month") as f:
            response=[]
            body=urlencode({"password":"x"*18}).encode()
            env={"PATH_INFO":"/login","REQUEST_METHOD":"POST","CONTENT_TYPE":"application/x-www-form-urlencoded","CONTENT_LENGTH":str(len(body)),"wsgi.input":BytesIO(body)}
            application(env,lambda s,h:response.append((s,dict(h))))
            status,headers=response[-1]
            self.assertEqual(status,"303 See Other")
            self.assertNotIn("WWW-Authenticate",headers)
            value=headers["Set-Cookie"]
            self.assertIn("HttpOnly",value)
            self.assertIn("Secure",value)
            self.assertTrue(authorized({"HTTP_COOKIE":value.split(";")[0]}))
            self.assertFalse(authorized({"HTTP_COOKIE":value.split(";")[0]+"a"}))
            application({"PATH_INFO":"/logout","REQUEST_METHOD":"POST"},lambda s,h:response.append((s,dict(h))))
            self.assertIn("Max-Age=0",response[-1][1]["Set-Cookie"])
            f.assert_not_called()
    def test_wrong_password_and_rate_limit(self):
        FAILURES.clear()
        try:
            with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*18}),patch("dashboard.fetch_month") as f:
                for i in range(9):
                    response=[]
                    body=b"password=wrong"
                    application({"PATH_INFO":"/login","REQUEST_METHOD":"POST","CONTENT_TYPE":"application/x-www-form-urlencoded","CONTENT_LENGTH":str(len(body)),"wsgi.input":BytesIO(body)},lambda s,h:response.append((s,dict(h))))
                    self.assertEqual(response[-1][0],"401 Unauthorized" if i<8 else "429 Too Many Requests")
                    self.assertNotIn("Set-Cookie",response[-1][1])
                    self.assertNotIn("WWW-Authenticate",response[-1][1])
                f.assert_not_called()
        finally: FAILURES.clear()
    def test_login_page_no_username(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*18}),patch("dashboard.fetch_month") as f:
            result=[]
            body=application({"PATH_INFO":"/","REQUEST_METHOD":"GET"},lambda s,h:result.append((s,dict(h))))[0]
            self.assertIn(b'type="password"',body)
            self.assertNotIn(b'name="username"',body)
            self.assertNotIn("WWW-Authenticate",result[0][1])
            f.assert_not_called()

    def test_browser_login_origin(self):
        FAILURES.clear()
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*18}),patch("dashboard.fetch_month") as f:
            for origin,site,expected in [
                ("https://github-cost-tracker.onrender.com","same-origin","303 See Other"),
                ("null","same-origin","303 See Other"),
                ("null","cross-site","403 Forbidden"),
                ("null",None,"403 Forbidden"),
                ("https://other.example","same-origin","403 Forbidden"),
                ("https://github-cost-tracker.onrender.com","cross-site","403 Forbidden"),
            ]:
                with self.subTest(origin=origin,site=site):
                    result=[]
                    body=urlencode({"password":"x"*18}).encode()
                    env={"PATH_INFO":"/login","REQUEST_METHOD":"POST","CONTENT_TYPE":"application/x-www-form-urlencoded","CONTENT_LENGTH":str(len(body)),"wsgi.input":BytesIO(body),"HTTP_ORIGIN":origin}
                    if site: env["HTTP_SEC_FETCH_SITE"]=site
                    application(env,lambda s,h:result.append((s,dict(h))))
                    self.assertEqual(result[0][0],expected)
                    self.assertEqual(result[0][1]["Referrer-Policy"],"same-origin")
                    self.assertEqual("Set-Cookie" in result[0][1],expected=="303 See Other")
            f.assert_not_called()

    def test_daily_details_closed(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30,"DASHBOARD_MODE":"live"}),patch("dashboard.fetch_month",return_value=([sample()],None,False)):
            # use November for current data; previous month gets empty rows
            def fetch(s,o,y,m,force=False): return ([sample()] if m==11 else [],None,False)
            with patch("dashboard.fetch_month",side_effect=fetch):
                result=[]
                body=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","QUERY_STRING":"month=2026-11","HTTP_COOKIE":COOKIE+"="+issue_session()},lambda s,h:result.append(s))[0]
                self.assertEqual(result,["200 OK"])
                self.assertIn(b'<details class="daily-details">',body)
                self.assertNotIn(b'<details open',body)
    def test_bridge_requires_secret_and_never_logs_in(self):
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30,"DASHBOARD_MODE":"live","CONTROL_COST_BRIDGE":"s"*48}),patch("dashboard.fetch_month",return_value=([],None,False)) as f:
            env={"PATH_INFO":"/integration/985","REQUEST_METHOD":"GET","QUERY_STRING":"month=2025-11"}
            status=[]
            application(env,lambda s,h:status.append(s))
            self.assertEqual(status,["403 Forbidden"])
            f.assert_not_called()
            status.clear()
            body=application(dict(env,HTTP_X_COST_BRIDGE="s"*48),lambda s,h:status.append(s))[0]
            self.assertEqual(status,["200 OK"])
            self.assertIn(b"GitHub Cost Tracker",body)
            self.assertNotIn(b'action="/logout"',body)
            self.assertTrue(f.called)


    def test_manual_report_is_labeled_as_test(self):
        report={"report_date":"2026-12-14","generated_at":"2026-12-14T12:00:00Z","report":"GitHub Cost Tracker — 2026-12-14 — manual-test — complete\nPrivate report"}
        with patch.dict(os.environ,{"REPORT_DATABASE_READ_URL":"postgresql://example/db"}),patch("dashboard.fetch_latest_report",return_value=report):
            from dashboard import latest_report_panel
            body=latest_report_panel()
        self.assertIn("otomatik çalışma değildir",body)
        self.assertNotIn("Son zamanlanmış tam rapor",body)

    def test_latest_scheduled_report_is_displayed_escaped(self):
        from datetime import datetime, timezone
        report={"report_date":"2026-12-14","generated_at":datetime(2026,12,14,tzinfo=timezone.utc).isoformat(),"report":"Private report\n<script>alert(1)</script>"}
        with patch.dict(os.environ,{"DASHBOARD_PASSWORD":"x"*30,"DASHBOARD_MODE":"live","REPORT_DATABASE_READ_URL":"postgresql://example/db"}),patch("dashboard.fetch_month",return_value=([],None,False)),patch("dashboard.fetch_latest_report",return_value=report):
            result=[]
            body=application({"PATH_INFO":"/","REQUEST_METHOD":"GET","QUERY_STRING":"month=2026-11","HTTP_COOKIE":COOKIE+"="+issue_session()},lambda s,h:result.append(s))[0].decode()
            self.assertEqual(result,["200 OK"])
            self.assertIn("Son zamanlanmış tam rapor",body)
            self.assertIn("Private report",body)
            self.assertIn("&lt;script&gt;",body)
            self.assertNotIn("<script>alert(1)</script>",body)

