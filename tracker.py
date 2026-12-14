import os, re, json, math, time, sys
import datetime as dt
from decimal import Decimal
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from collections import defaultdict
from report_store import save_report

TZ=ZoneInfo("Europe/Istanbul")
UTC=dt.timezone.utc
ACCOUNTS=(("985","emirhankaya985-cloud"),("AFK","emirhankaya-AFK"))
class Error(Exception): pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
opener=build_opener(NoRedirect())
def request(url, headers=None, data=None):
    with opener.open(Request(url,headers=headers or {},data=data),timeout=15) as r:
        return json.load(r,parse_float=Decimal)
class API:
    def __init__(self, token):
        self.headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2026-03-10","User-Agent":"github-cost-tracker"}
        self.left=4400
        self.deadline=time.monotonic()+350
    def get(self,path,**params):
        if self.left<=0 or time.monotonic()>self.deadline: raise Error("limit")
        self.left-=1
        return request("https://api.github.com"+path+"?"+urlencode(params),self.headers)
    def pages(self,path,key=None,cap=100,**params):
        out=[]
        for p in range(1,cap+1):
            v=self.get(path,per_page=100,page=p,**params)
            a=v if key is None else v[key]
            if not isinstance(a,list): raise Error("bad response")
            out.extend(a)
            if len(a)<100: return out,True
        return out,False

def stamp(s): return dt.datetime.fromisoformat(s.replace("Z","+00:00"))
def midnight(d): return dt.datetime.combine(d,dt.time.min,TZ).astimezone(UTC)
def periods(d):
    x=[("Günlük",d-dt.timedelta(days=1),d)]
    if d.weekday()==0: x.append(("Haftalık",d-dt.timedelta(days=7),d))
    if d.day==1: x.append(("Aylık",(d-dt.timedelta(days=1)).replace(day=1),d))
    return x
def rate(j):
    l=j.get("labels") or []
    if len(l)!=1 or not re.fullmatch(r"GitHub Actions(?: [0-9]+)?",j.get("runner_name") or ""): return None
    if j.get("runner_group_name") not in ("GitHub Actions","Default"): return None
    # Official standard runner prices checked 2026-11-28.
    for labels,v in [(("ubuntu-slim",),"0.002"),(("ubuntu-24.04-arm","ubuntu-22.04-arm"),"0.005"),(("ubuntu-latest","ubuntu-24.04","ubuntu-22.04"),"0.006"),(("windows-latest","windows-2022","windows-2025","windows-2025-vs2026","windows-11-arm"),"0.010"),(("macos-latest","macos-14","macos-15","macos-26","macos-15-intel","macos-26-intel"),"0.062")]:
        if l[0] in labels: return Decimal(v)
    return None
def cost(j):
    r=rate(j)
    if r is None or j.get("status")!="completed" or j.get("conclusion")=="skipped" or not j.get("started_at") or not j.get("completed_at"): return None
    seconds=(stamp(j["completed_at"])-stamp(j["started_at"])).total_seconds()
    return math.ceil(seconds/60)*r if seconds>=0 else None
def discover(api,owner):
    if api.get("/user").get("login","").lower()!=owner.lower(): raise Error("wrong owner")
    rows,full=api.pages("/user/repos",affiliation="owner",visibility="all")
    return list({r["id"]:r for r in rows if r.get("owner",{}).get("login","").lower()==owner.lower()}.values()),full
def billing(api,owner,month):
    try:
        rows=api.get("/users/"+owner+"/settings/billing/usage",year=month.year,month=month.month)["usageItems"]
        if not isinstance(rows,list): return None
        return sum((Decimal(str(r["netAmount"])) for r in rows if str(r.get("product","")).lower()=="actions"),Decimal(0))
    except Exception: return None

def month_starts(today, count=24):
    y,m=today.year,today.month
    out=[]
    for _ in range(count):
        out.append(dt.date(y,m,1))
        y,m=(y-1,12) if m==1 else (y,m-1)
    return list(reversed(out))

def billing_rows(api,owner,today):
    rows=[]
    for month in month_starts(today):
        response=api.get("/users/"+owner+"/settings/billing/usage",year=month.year,month=month.month)
        items=response.get("usageItems")
        if not isinstance(items,list): raise Error("billing response")
        # Each calendar month is fetched once; overlapping windows are derived
        # from this canonical set and are never added together.
        rows.extend(items)
    return rows

def _row_date(row):
    try: return dt.date.fromisoformat(str(row["date"])[:10])
    except (KeyError,ValueError,TypeError): raise Error("billing row date")

def _money(row):
    try: values={k:Decimal(str(row[k])) for k in ("grossAmount","discountAmount","netAmount")}
    except (KeyError,ValueError,TypeError): raise Error("billing row amount")
    if not all(v.is_finite() for v in values.values()): raise Error("billing row amount")
    return values

def _month_shift(day,months):
    idx=day.year*12+day.month-1+months
    return dt.date(idx//12,idx%12+1,1)

def summarize_usage(rows,owner,repos,start,end):
    """Aggregate Actions usage for [start,end); unavailable is never zero."""
    repo_map={}
    name_counts={}
    for repo in repos:
        name=str(repo.get("name","")).casefold()
        name_counts[name]=name_counts.get(name,0)+1
    for repo in repos:
        full=str(repo.get("full_name","")).casefold()
        name=str(repo.get("name","")).casefold()
        if full: repo_map[full]=repo
        if name and name_counts[name]==1: repo_map[name]=repo
    totals={k:Decimal(0) for k in ("grossAmount","discountAmount","netAmount")}
    qty=defaultdict(Decimal)
    repos_out={}
    row_count=0
    seen_ids=set()
    for row in rows:
        if str(row.get("product","")).casefold()!="actions": continue
        day=_row_date(row)
        if not (start<=day<end): continue
        rid=row.get("id") or row.get("usageItemId")
        if rid is not None:
            rid=str(rid)
            if rid in seen_ids: continue
            seen_ids.add(rid)
        values=_money(row)
        row_count+=1
        for k,v in values.items(): totals[k]+=v
        if row.get("quantity") is not None:
            unit=str(row.get("unitType") or "unknown")
            try: amount=Decimal(str(row["quantity"]))
            except Exception: raise Error("billing row quantity")
            if not amount.is_finite(): raise Error("billing row quantity")
            qty[unit]+=amount
        raw=str(row.get("repositoryName") or "").strip()
        key=raw.casefold()
        if key in repo_map: repo=repo_map[key]
        elif "/" in key and key.rsplit("/",1)[-1] in repo_map:
            candidate=repo_map[key.rsplit("/",1)[-1]]
            repo=candidate if key.startswith(owner.casefold()+"/") else None
        else: repo=repo_map.get(key)
        label=str(repo.get("full_name")) if repo else (raw or "Depo bilgisi yok")
        visibility=("private" if repo["private"] else "public") if repo else "unmapped"
        bucket=repos_out.setdefault(label,{"visibility":visibility,"grossAmount":Decimal(0),"discountAmount":Decimal(0),"netAmount":Decimal(0),"rows":0})
        bucket["rows"]+=1
        for k,v in values.items(): bucket[k]+=v
    if totals["grossAmount"]-totals["discountAmount"]!=totals["netAmount"]: raise Error("billing amount mismatch")
    return {"available":True,"period":{"start":start.isoformat(),"end_exclusive":end.isoformat()},
            "grossAmount":totals["grossAmount"],"discountAmount":totals["discountAmount"],
            "netAmount":totals["netAmount"],"quantity":dict(qty),"rows":row_count,
            "repositories":repos_out}

def account_report(api,owner,today):
    repos,complete=discover(api,owner)
    if not complete: raise Error("repository inventory incomplete")
    rows=billing_rows(api,owner,today)
    # Billing usage dates are UTC; exclude today's still-open UTC day.
    end=dt.datetime.now(UTC).date()
    month_start=end.replace(day=1)
    windows={
        "daily_previous_complete_utc_day":(end-dt.timedelta(days=1),end),
        "weekly_previous_7_complete_utc_days":(end-dt.timedelta(days=7),end),
        "month_to_date":(month_start,end),
        "rolling_3_months":(_month_shift(month_start,-2),end),
        "rolling_1_year":(end-dt.timedelta(days=365),end),
        "cumulative_api_window_24_months":(month_starts(end,24)[0],end),
    }
    result={}
    for name,(start,stop) in windows.items():
        result[name]=summarize_usage(rows,owner,repos,start,stop)
        result[name]["period"]["end_inclusive"]=(stop-dt.timedelta(days=1)).isoformat()
    return {"status":"complete","owner":owner,
            "repository_inventory":{"count":len(repos),"public":sum(not r.get("private") for r in repos),"private":sum(bool(r.get("private")) for r in repos)},
            "windows":result,
            "finalized_invoice":"Not provided by the usageItems endpoint; these are usage amounts, not a finalized invoice."}

def _json_default(value):
    if isinstance(value,(Decimal,dt.date,dt.datetime)): return str(value)
    raise TypeError(type(value).__name__)

def build_billing_report(today=None):
    today=today or dt.datetime.now(TZ).date()
    accounts={}
    errors=[]
    for suffix,owner in ACCOUNTS:
        token=os.getenv("GH_TOKEN_"+suffix,"")
        if not token:
            accounts[suffix]={"status":"unavailable","error":"Token not configured; amounts unavailable"}
            errors.append(owner)
            continue
        try:
            api=API(token)
            if api.get("/user").get("login","").casefold()!=owner.casefold(): raise Error("token identity mismatch")
            accounts[suffix]=account_report(api,owner,today)
        except Exception:
            accounts[suffix]={"status":"unavailable","error":"Official billing or repository data unavailable; amounts are not zero"}
            errors.append(owner)
    return {"report_date":today.isoformat(),
            "source":"scheduled" if os.getenv("GITHUB_EVENT_NAME")=="schedule" else "manual",
            "status":"complete" if not errors else "incomplete",
            "accounts":accounts,
            "scope":"Official GitHub Billing usageItems; Actions product; gross, discount and net values; no estimated runner costs.",
            "finalized_invoice":"Unavailable from this usage endpoint; net usage is not a finalized invoice."}

def report_text(report):
    lines=["GitHub Cost Tracker — "+report["report_date"]+" — "+report["source"]+" — "+report["status"]]
    for suffix,owner in ACCOUNTS:
        account=report["accounts"].get(suffix,{})
        lines.append("\n"+owner)
        if account.get("status")!="complete":
            lines.append(account.get("error","Billing data unavailable"))
            continue
        inventory=account["repository_inventory"]
        lines.append("Depolar: "+str(inventory["count"])+" ("+str(inventory["public"])+" public, "+str(inventory["private"])+" private)")
        for name,item in account["windows"].items():
            lines.append(name+": brüt $"+str(item["grossAmount"])+", indirim $"+str(item["discountAmount"])+", net kullanım $"+str(item["netAmount"])+" (satır "+str(item["rows"])+")")
            lines.append("  Depolar: "+json.dumps(item["repositories"],ensure_ascii=False,default=_json_default,sort_keys=True))
        lines.append(account["finalized_invoice"])
    lines.append(report["finalized_invoice"])
    return "\n".join(lines)

def scan(api,repos,start,end):
    a,b=midnight(start),midnight(end)
    window=(a-dt.timedelta(days=7)).isoformat().replace("+00:00","Z")+".."+b.isoformat().replace("+00:00","Z")
    public=private=Decimal(0)
    known=unknown=ok=failed=pending=errors=covered=0
    seen=set()
    for r in repos:
        try:
            path="/repos/"+r["full_name"]
            runs,full=api.pages(path+"/actions/runs","workflow_runs",cap=10,created=window)
            for run in runs:
                try:
                    jobs,complete=api.pages(path+"/actions/runs/"+str(run["id"])+"/jobs","jobs",filter="all")
                    full=full and complete
                    for j in jobs:
                        if j["id"] in seen: continue
                        seen.add(j["id"])
                        if not j.get("completed_at"):
                            if j.get("started_at") and a<=stamp(j["started_at"])<b: pending+=1
                            continue
                        if not a<=stamp(j["completed_at"])<b or j.get("conclusion")=="skipped": continue
                        ok+=j.get("conclusion")=="success"
                        failed+=j.get("conclusion")=="failure"
                        c=cost(j)
                        if c is None: unknown+=1; continue
                        known+=1
                        if r.get("private"): private+=c
                        else: public+=c
                except Exception: full=False
            covered+=int(full)
            errors+=int(not full)
        except Exception: errors+=1
    return public,private,known,unknown,ok,failed,pending,covered,errors
def send(msg):
    token=os.getenv("TELEGRAM_BOT_TOKEN","")
    chat=os.getenv("TELEGRAM_CHAT_ID","")
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token) or not re.fullmatch(r"-?[0-9]+",chat): raise Error("missing Telegram")
    for i in range(0,len(msg),3500):
        result=request("https://api.telegram.org/bot"+token+"/sendMessage",data=urlencode({"chat_id":chat,"text":msg[i:i+3500]}).encode())
        if result.get("ok") is not True: raise Error("Telegram rejected")
def telegram_configured():
    token=os.getenv("TELEGRAM_BOT_TOKEN", "")
    chat=os.getenv("TELEGRAM_CHAT_ID", "")
    if not token and not chat: return False
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+",token) or not re.fullmatch(r"-?[0-9]+",chat): raise Error("incomplete Telegram configuration")
    return True


def main():
    mode=os.getenv("TRACKER_MODE","verify")
    if mode not in ("verify","report"): raise Error("mode")
    today=dt.datetime.now(TZ).date()
    if mode=="verify":
        for suffix,owner in ACCOUNTS:
            token=os.getenv("GH_TOKEN_"+suffix,"")
            if not token: raise Error("missing account token")
            api=API(token)
            if api.get("/user").get("login","").casefold()!=owner.casefold(): raise Error("token identity mismatch")
            rows=api.get("/users/"+owner+"/settings/billing/usage",year=dt.datetime.now(UTC).year,month=dt.datetime.now(UTC).month).get("usageItems")
            if not isinstance(rows,list): raise Error("billing unavailable")
        print("Both official billing APIs responded; this is an access check, not a report.")
        return
    report=build_billing_report(today)
    event=os.getenv("GITHUB_EVENT_NAME")
    if event=="workflow_dispatch":
        report={**report,"source":"manual-test"}
    body=report_text(report)
    if event in ("schedule","workflow_dispatch"):
        source="scheduled" if event=="schedule" else "manual-test"
        if report["status"]=="complete":
            saved=save_report(today,body,source=source)
            print(("Private "+source+" report saved for "+today.isoformat()+".") if saved
                  else ("Existing report retained; "+source+" did not replace it."))
        else:
            print("Report not saved: one or more account datasets are unavailable.")
    elif report["status"]=="complete" and telegram_configured():
        # Preserve the explicit manual Telegram path; scheduled runs never call it.
        send(body)
        print("Manual report generated and delivered; private details are not logged.")
    else:
        print("Manual report was not persisted or delivered; private details are not logged.")
    if report["status"]!="complete": raise Error("one or more account datasets unavailable")

if __name__=="__main__":
    try: main()
    except Exception:
        print("Tracker incomplete. Check account access and configured secrets.")
        sys.exit(1)

