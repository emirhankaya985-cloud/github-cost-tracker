import os, re, json, math, time, sys
import datetime as dt
from decimal import Decimal
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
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
    notify=mode=="report" and telegram_configured()
    if not notify and mode=="report":
        print("Telegram disabled; generating full report without notification.")
    today=dt.datetime.now(TZ).date()
    month=dt.datetime.now(UTC).date()
    lines=["GitHub Cost Tracker | "+str(today)]
    good=True
    for suffix,owner in ACCOUNTS:
        lines.append("\n"+owner)
        token=os.getenv("GH_TOKEN_"+suffix,"")
        if not token:
            lines.append("Token eklenmedi; hesap taranmadı.")
            good=False
            continue
        api=API(token)
        try:
            repos,full=discover(api,owner)
            n=sum(not r.get("private") for r in repos)
            lines.append(f"Kimlik doğrulandı. Erişilen depo: {len(repos)} ({n} public, {len(repos)-n} private).")
            if not full or not repos: good=False; lines.append("Depo listesi eksik.")
            probe=next((r for r in repos if r.get("private")),repos[0] if repos else None)
            if probe:
                api.get("/repos/"+probe["full_name"]+"/actions/runs",per_page=1)
                lines.append("Actions okuma: başarılı.")
            net=billing(api,owner,month)
            if net is None: good=False; lines.append("Resmi Actions net kullanım: doğrulanamadı.")
            else:
                lines.append(f"UTC ayı {month:%Y-%m} resmi Actions net kullanım: {net:.3f} USD"+(" | ÜCRETLİ KULLANIM UYARISI" if net>0 else ""))
            lines.append("Kesin kalan kota: doğrulanamadı. Net kullanım, kesin fatura veya kota değildir.")
            if mode=="report":
                for title,a,b in periods(today):
                    pub,prv,k,u,s,f,p,c,e=scan(api,repos,a,b)
                    lines.append(f"{title} {a} – {b-dt.timedelta(days=1)} | Public tahmini tasarruf {pub:.3f} USD | Private tahmini brüt {prv:.3f} USD")
                    lines.append(f"İş: {k} fiyatlandı, {u} belirsiz, {s} başarılı, {f} başarısız, {p} devam ediyor. Depo kapsamı {c}/{len(repos)}, hata {e}.")
                    if e or u or not full: lines.append("KISMİ TAHMİN; eksik veri sıfır kabul edilmedi.")
                    if e: good=False
                lines.append("Güncel görünürlük, standart runner fiyatı, iş bitiş tarihi; 7 günlük lookback. Faturadan ayrı.")
        except Exception:
            lines.append("GitHub erişimi başarısız; veri doğrulanmadı.")
            good=False
    if not good: raise Error("incomplete")
    if mode=="report":
        report="\n".join(lines)
        if os.getenv("GITHUB_EVENT_NAME")=="schedule":
            save_report(today, report, os.getenv("GITHUB_RUN_ID",""), os.getenv("GITHUB_RUN_ATTEMPT",""), os.getenv("GITHUB_SHA",""))
            print("Scheduled report stored; both accounts verified; private details not logged.")
        if notify:
            send(report)
            print("Telegram delivery confirmed; private details not logged.")
        elif os.getenv("GITHUB_EVENT_NAME")!="schedule":
            print("Full report generated; private details not logged. No notification sent.")
    else:
        print("Both accounts verified; private details not logged. No notification sent.")
if __name__=="__main__":
    try: main()
    except Exception:
        print("Tracker incomplete. Check account access and configured secrets.")
        sys.exit(1)
