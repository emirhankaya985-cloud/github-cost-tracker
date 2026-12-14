"""Private on-demand billing dashboard; no background jobs."""
import calendar, datetime as dt, hmac, html, os, threading, time, secrets, re
from http.cookies import SimpleCookie, CookieError
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from urllib.parse import parse_qs
from tracker import API, ACCOUNTS, UTC
from report_store import latest_report as fetch_latest_report
ZERO=Decimal(0)
FIELDS=("grossAmount","discountAmount","netAmount")
CACHE={}
LOCK=threading.Lock()
def esc(v): return html.escape(str(v),quote=True)
def cash(v): return "—" if v is None else "$"+format(v,",.2f").replace(",","X").replace(".",",").replace("X",".")
def blank(): return dict.fromkeys(FIELDS,ZERO)
def add(a,b):
    for k in FIELDS: a[k]+=b[k]
def previous(y,m): return (y-1,12) if m==1 else (y,m-1)
def months(y,m,n):
    out=[]
    for _ in range(n):
        out.append((y,m)); y,m=previous(y,m)
    return out
def aggregate(rows,owner,y,m,product="Actions"):
    if not isinstance(rows,list): raise ValueError("invalid response")
    result={"total":blank(),"repos":defaultdict(blank),"days":defaultdict(blank),"skus":defaultdict(blank),"products":defaultdict(blank),"quantity":defaultdict(lambda:ZERO),"rows":0}
    for row in rows:
        date=dt.date.fromisoformat(row["date"][:10])
        if (date.year,date.month)!=(y,m): raise ValueError("unexpected date")
        a={k:Decimal(str(row[k])) for k in FIELDS}
        if not all(v.is_finite() for v in a.values()): raise ValueError("invalid money")
        p=str(row["product"])
        add(result["products"][p],a)
        if product!="all" and p.casefold()!=product.casefold(): continue
        name=str(row.get("repositoryName") or "Depo belirtilmemiş")
        if "/" in name:
            prefix,rest=name.split("/",1)
            name=rest if prefix.casefold()==owner.casefold() else "Diğer / sahiplik doğrulanmadı"
        sku=str(row.get("sku") or "Belirtilmemiş")
        add(result["total"],a); add(result["repos"][name],a); add(result["days"][date.day],a); add(result["skus"][sku],a)
        if row.get("quantity") is not None and row.get("unitType"):
            q=Decimal(str(row["quantity"]))
            if not q.is_finite(): raise ValueError("invalid quantity")
            result["quantity"][(sku,str(row["unitType"]))]+=q
        result["rows"]+=1
    return result
def change(a,b):
    if a is None or b is None: return "—"
    if b==0: return "%0" if a==0 else "Yeni kullanım"
    return f"{(a-b)/abs(b)*100:+.1f}%"
def share(a,b): return "—" if b<=0 else f"%{a/b*100:.1f}"
def fetch_month(suffix,owner,y,m,force=False):
    token=os.getenv("GH_TOKEN_"+suffix,"")
    if not token: return None,"Token eklenmemiş",False
    k=(suffix,y,m)
    with LOCK:
        entry=CACHE.get(k)
        if entry and time.monotonic()-entry[0]<(30 if force else 300): return entry[1],None,True
    try:
        api=API(token)
        if api.get("/user").get("login","").casefold()!=owner.casefold(): return None,"Token farklı hesaba ait",False
        rows=api.get("/users/"+owner+"/settings/billing/usage",year=y,month=m)["usageItems"]
        aggregate(rows,owner,y,m,"all")
        with LOCK:
            CACHE[k]=(time.monotonic(),rows)
            while len(CACHE)>32: CACHE.pop(next(iter(CACHE)))
        return rows,None,False
    except Exception: return None,"GitHub verisi doğrulanamadı (izin, ağ veya API yanıtı)",False
SESSION_KEY=secrets.token_bytes(32)
SESSION_SECONDS=12*60*60
LOGIN_LOCK=threading.Lock()
FAILURES=[]
COOKIE="__Host-cost_session"
def signature(value):
    key=hmac.digest(SESSION_KEY,os.getenv("DASHBOARD_PASSWORD","").encode(),"sha256")
    return hmac.new(key,value.encode(),"sha256").hexdigest()
def issue_session():
    value=str(int(time.time())+SESSION_SECONDS)+"."+secrets.token_hex(16)
    return value+"."+signature(value)
def authorized(env):
    if len(os.getenv("DASHBOARD_PASSWORD",""))<16: return False
    try:
        cookies=SimpleCookie()
        cookies.load(env.get("HTTP_COOKIE","")[:4096])
        value=cookies[COOKIE].value
        if not re.fullmatch(r"[0-9]{1,12}\.[0-9a-f]{32}\.[0-9a-f]{64}",value): return False
        payload,sig=value.rsplit(".",1)
        expiry=int(payload.split(".",1)[0])
        return time.time()<expiry<=time.time()+SESSION_SECONDS and hmac.compare_digest(sig,signature(payload))
    except (KeyError,ValueError,CookieError): return False
def cookie(value,age):
    return ("Set-Cookie",COOKIE+"="+value+"; Path=/; Max-Age="+str(age)+"; Secure; HttpOnly; SameSite=Strict")
def login_page(message=""):
    return shell('<section style="max-width:420px;margin:12vh auto"><small>GITHUB · ÖZEL PANEL</small><h1>GitHub Cost Tracker</h1><p>Devam etmek için şifreni gir.</p>'+('<p class="warn" role="alert">'+esc(message)+'</p>' if message else '')+'<form method="post" action="/login" style="display:grid"><label>Şifre<input type="password" name="password" autocomplete="current-password" maxlength="256" required autofocus></label><button type="submit">Giriş yap</button></form></section>')
def login(env,start):
    origin=env.get("HTTP_ORIGIN")
    site=env.get("HTTP_SEC_FETCH_SITE")
    # A no-referrer policy can make same-origin form POSTs carry Origin: null.
    if site=="cross-site" or (origin not in (None,"","https://github-cost-tracker.onrender.com") and not (origin=="null" and site=="same-origin")):
        return reply(start,"403 Forbidden",login_page("Geçersiz istek."))
    try:
        size=int(env.get("CONTENT_LENGTH") or "0")
        if not 1<=size<=2048 or not env.get("CONTENT_TYPE","").startswith("application/x-www-form-urlencoded"): raise ValueError()
        fields=parse_qs(env["wsgi.input"].read(size).decode("utf-8"),max_num_fields=4)
        password=fields.get("password",[""])[0]
    except (ValueError,KeyError,UnicodeError):
        return reply(start,"400 Bad Request",login_page("Geçersiz istek."))
    now=time.monotonic()
    with LOGIN_LOCK:
        FAILURES[:]=[t for t in FAILURES if now-t<60]
        if len(FAILURES)>=8:
            return reply(start,"429 Too Many Requests",login_page("Çok fazla deneme. Bir dakika sonra tekrar dene."),(("Retry-After","60"),))
        if not hmac.compare_digest(password.encode(),os.getenv("DASHBOARD_PASSWORD","").encode()):
            FAILURES.append(now)
            return reply(start,"401 Unauthorized",login_page("Şifre yanlış."))
        FAILURES.clear()
    return reply(start,"303 See Other","",(("Location","/"),cookie(issue_session(),SESSION_SECONDS)))
def reply(start,status,body,extra=()):
    headers=[("Content-Type","text/html; charset=utf-8"),("Cache-Control","no-store, private, max-age=0"),("X-Content-Type-Options","nosniff"),("X-Frame-Options","DENY"),("Referrer-Policy","same-origin"),("X-Robots-Tag","noindex, nofollow"),("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")]
    start(status,headers+list(extra)); return [body.encode()]
CSS="""*{box-sizing:border-box}body{margin:0;background:#0c1220;color:#e7eef9;font:15px system-ui,sans-serif}main{max-width:1180px;margin:auto;padding:28px 20px 60px}header{display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap;margin-bottom:22px}h1{font-size:30px;letter-spacing:-1px;margin:6px 0}h2{font-size:19px;margin:18px 0 12px}p{line-height:1.55}small,.muted{color:#a0afc4}a{color:#9bc4ff}form{display:flex;gap:12px;align-items:end;flex-wrap:wrap;background:#151e2e;border:1px solid #29364b;border-radius:14px;padding:16px;margin-bottom:22px}label{display:grid;gap:6px;color:#b9c6d7;font-size:13px}select,input,button{font:inherit;background:#202d43;border:1px solid #40516a;color:#f1f5fb;padding:10px;border-radius:8px}button{background:#80b5ff;color:#10213e;font-weight:700;cursor:pointer}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:13px;margin-bottom:18px}.card,section{background:#151e2e;border:1px solid #29364b;border-radius:14px;padding:18px;margin-bottom:18px}.card{margin:0}.value{font-size:27px;font-weight:750;margin:8px 0}.green{color:#68e2b2}.warn{color:#ffc875}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:14px;text-align:left}th,td{padding:11px 8px;border-bottom:1px solid #29364b;white-space:nowrap}th{color:#aabbd1;font-weight:600}.chart{display:flex;gap:5px;align-items:end;overflow-x:auto;padding:10px 0}.col{flex:1;min-width:24px;text-align:center}.column{height:110px;display:flex;align-items:end;justify-content:center}.column i{width:70%;background:#80b5ff;border-radius:5px 5px 0 0}footer{color:#a0afc4;font-size:12px}@media(max-width:550px){main{padding:16px 12px}h1{font-size:24px}.value{font-size:23px}.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.card{padding:12px}form label{flex:1;min-width:120px}button{width:100%}}"""
def shell(body): return '<!doctype html><html lang="tr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>GitHub Cost Tracker</title><style>'+CSS+'</style><main>'+body+'</main></html>'
def card(title,value,detail="",cls=""):
    return '<div class="card"><small>'+esc(title)+'</small><div class="value '+cls+'">'+esc(value)+'</div><small>'+esc(detail)+'</small></div>'
def table(headers,rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in r)+'</tr>' for r in rows)+'</tbody></table></div>'
def options(values,selected):
    return ''.join('<option value="'+esc(v)+'"'+(' selected' if v==selected else '')+'>'+esc(label)+'</option>' for v,label in values)
def chart(values):
    peak=max([v for _,v in values if v is not None]+[ZERO])
    return '<div class="chart" role="img" aria-label="Brüt kullanım grafiği">'+''.join('<div class="col" title="'+esc(str(label)+' '+cash(v))+'"><div class="column"><i style="height:'+str(max(0,min(100,int(v/peak*100))) if v is not None and peak>0 else 0)+'%"></i></div><small>'+esc(label)+'</small></div>' for label,v in values)+'</div>'
def section(owner,y,m,product,records,history):
    current=records[(y,m)]
    if current[0] is None: return '<section><h2>'+esc(owner)+'</h2><p class="warn">'+esc(current[1])+'</p></section>'
    now=aggregate(current[0],owner,y,m,product)
    py,pm=previous(y,m); prev=records[(py,pm)]
    old=aggregate(prev[0],owner,py,pm,product) if prev[0] is not None else None
    a,b=now["total"],old["total"] if old else None
    g,d,n=(a[k] for k in FIELDS)
    out='<section><h2>'+esc(owner)+'</h2><p class="muted">'+('Bellek önbelleği' if current[2] else 'GitHub API’den alındı')+' · '+str(now["rows"])+' kullanım satırı · UTC fatura dönemi</p><div class="grid">'
    out+=card("Brüt kullanım",cash(g),"Önceki ay: "+cash(b["grossAmount"] if b else None))+card("İndirim / tasarruf",cash(d),"Brüt değerin "+share(d,g),"green")+card("Net ölçümlenen ücret",cash(n),"Nihai fatura değildir","warn" if n>0 else "green")+card("Aylık brüt değişim",change(g,b["grossAmount"] if b else None),"Önceki tam aya göre")+'</div>'
    today=dt.datetime.now(UTC).date()
    if (y,m)==(today.year,today.month): out+='<p class="muted">Devam eden ay: önceki tam ayla kıyaslama eşit gün sayısı değildir.</p>'
    if old: out+='<h2>Önceki ay karşılaştırması</h2>'+table(["Gösterge","Önceki ay","Seçili ay","Değişim"],[(label,cash(b[k]),cash(a[k]),change(a[k],b[k])) for k,label in zip(FIELDS,("Brüt","İndirim","Net"))])
    else: out+='<p class="warn">Önceki ay verisi alınamadı.</p>'
    count=today.day if (y,m)==(today.year,today.month) else calendar.monthrange(y,m)[1]
    out+='<h2>Günlük kullanım</h2>'+chart([(day,now["days"].get(day,blank())["grossAmount"]) for day in range(1,count+1)])
    out+='<details class="daily-details"><summary style="cursor:pointer;padding:12px 0;font-weight:600;color:#8ab9ff">Günlük detayları göster / gizle</summary>'+table(["Gün","Brüt","İndirim","Net"],[(f"{day:02d}.{m:02d}",*[cash(now["days"].get(day,blank())[k]) for k in FIELDS]) for day in range(1,count+1)])+"</details>"
    names=set(now["repos"])|(set(old["repos"]) if old else set())
    rows=[]
    for name in sorted(names,key=lambda name:(-now["repos"].get(name,blank())["grossAmount"],name)):
        cur=now["repos"].get(name,blank()); last=old["repos"].get(name,blank()) if old else None
        rows.append((name,*[cash(cur[k]) for k in FIELDS],share(cur["grossAmount"],g),cash(last["grossAmount"] if last else None),change(cur["grossAmount"],last["grossAmount"] if last else None)))
    out+='<h2>Depo analizi</h2>'+table(["Depo","Brüt","İndirim","Net","Pay","Önceki ay","Değişim"],rows)
    out+='<h2>Ürün ve runner türleri</h2>'+table(["Ürün","Brüt","İndirim","Net"],[(name,*[cash(v[k]) for k in FIELDS]) for name,v in sorted(now["products"].items())])
    out+=table(["SKU","Brüt","İndirim","Net"],[(name,*[cash(v[k]) for k in FIELDS]) for name,v in sorted(now["skus"].items())])
    out+=table(["SKU","Miktar","Birim"],[(sku,str(q),unit) for (sku,unit),q in sorted(now["quantity"].items())])
    if history>2:
        trend=[]
        for yy,mm in reversed(months(y,m,history)):
            item=records[(yy,mm)]
            v=aggregate(item[0],owner,yy,mm,product)["total"] if item[0] is not None else None
            trend.append((f"{yy}-{mm:02d}",v))
        out+='<h2>Aylık trend</h2>'+chart([(label,v["grossAmount"] if v else None) for label,v in trend])
        out+=table(["Ay","Brüt","İndirim","Net"],[(label,*[cash(v[k] if v else None) for k in FIELDS]) for label,v in trend])
    return out+'<p class="muted">Kesin kalan Compute ve Storage kotası bu API’den doğrulanamıyor. İndirimler public kullanım ve diğer dahil hakları birlikte içerebilir.</p></section>'
def latest_report_panel():
    if not os.getenv("REPORT_DATABASE_READ_URL"):
        return '<section><h2>Son zamanlanmış tam rapor</h2><p class="warn">Rapor deposu bağlantısı ayarlanmamış.</p></section>'
    try:
        report=fetch_latest_report()
    except Exception:
        return '<section><h2>Son zamanlanmış tam rapor</h2><p class="warn">Rapor deposu okunamadı.</p></section>'
    if report is None:
        return '<section><h2>Son zamanlanmış tam rapor</h2><p class="muted">Henüz zamanlanmış rapor kaydı yok.</p></section>'
    is_test=" — manual-test — complete" in report["report"].split("\n",1)[0]
    title="Son manuel test raporu (otomatik çalışma değildir)" if is_test else "Son zamanlanmış tam rapor"
    return '<section><h2>'+esc(title)+'</h2><p class="muted">Rapor tarihi: '+esc(report["report_date"])+' · Oluşturulma: '+esc(report["generated_at"])+'</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere;max-height:65vh;overflow:auto">'+esc(report["report"])+'</pre></section>'
def application(env,start):
    path=env.get("PATH_INFO","/")
    if path=="/health": return reply(start,"200 OK","OK")
    embedded=path=="/integration/985"
    if embedded:
        secret=os.getenv("CONTROL_COST_BRIDGE","")
        supplied=env.get("HTTP_X_COST_BRIDGE","")
        if len(secret)<32 or not hmac.compare_digest(secret.encode(),supplied.encode()):
            return reply(start,"403 Forbidden","Forbidden")
    if len(os.getenv("DASHBOARD_PASSWORD",""))<16: return reply(start,"503 Service Unavailable","Dashboard not configured")
    method=env.get("REQUEST_METHOD","GET")
    if path=="/login" and method=="POST": return login(env,start)
    if path=="/logout" and method=="POST":
        return reply(start,"303 See Other","",(("Location","/"),cookie("",0)))
    if path not in ("/","/integration/985") or method!="GET": return reply(start,"404 Not Found","Not found")
    if not embedded and not authorized(env): return reply(start,"200 OK",login_page())
    logout='' if embedded else '<form method="post" action="/logout" style="justify-content:end"><button type="submit">Çıkış yap</button></form>'
    if os.getenv("DASHBOARD_MODE")=="snapshot":
        from snapshot import render_snapshot
        try: return reply(start,"200 OK",shell(render_snapshot(env)+logout))
        except (ValueError, KeyError, TypeError): return reply(start,"503 Service Unavailable","Snapshot not configured")
    now=dt.datetime.now(UTC)
    q=parse_qs(env.get("QUERY_STRING","")[:500])
    def get(k,default): return q.get(k,[default])[0]
    chosen=get("account","985"); product=get("product","Actions")
    if chosen not in ("985","AFK","both") or product not in ("Actions","all"): return reply(start,"400 Bad Request","Invalid selection")
    try:
        y,m=map(int,get("month",f"{now.year}-{now.month:02d}").split("-"))
        d=dt.date(y,m,1); history=int(get("history","2"))
        if d>now.date() or d<dt.date(now.year-2,1,1) or history not in (2,6,12): raise ValueError()
    except ValueError: return reply(start,"400 Bad Request","Invalid month or history")
    dates=months(y,m,history); accounts=[(s,o) for s,o in ACCOUNTS if chosen in (s,"both")]
    out='<header><div><small>GITHUB · ÖZEL PANEL</small><h1>GitHub Cost Tracker</h1><small>Gerçek kullanım, indirim ve maliyet analizi</small></div><a href="https://github.com/settings/billing" target="_blank" rel="noopener">GitHub faturalandırma ↗</a></header>'
    out+='<form method="get"><label>Hesap<select name="account">'+options([("985","985"),("AFK","AFK"),("both","İkisi")],chosen)+'</select></label><label>Ay<input type="month" name="month" value="'+f"{y}-{m:02d}"+'" max="'+f"{now.year}-{now.month:02d}"+'" required></label><label>Ürün<select name="product">'+options([("Actions","Actions"),("all","Tüm ürünler")],product)+'</select></label><label>Geçmiş<select name="history">'+options([("2","2 ay"),("6","6 ay"),("12","12 ay")],str(history))+'</select></label><button>Göster</button><button name="refresh" value="1">Verileri yenile</button></form><p class="muted">Otomatik yenileme yok. Yalnız yetkili sayfa isteğinde sorgu yapılır.</p>'
    out+=latest_report_panel()
    with ThreadPoolExecutor(max_workers=4) as pool:
        tasks={(s,yy,mm):pool.submit(fetch_month,s,o,yy,mm,get("refresh","")=="1") for s,o in accounts for yy,mm in dates}
        records={k:f.result() for k,f in tasks.items()}
    if len(accounts)==2:
        totals=[aggregate(records[(s,y,m)][0],o,y,m,product)["total"] if records[(s,y,m)][0] is not None else None for s,o in accounts]
        if all(t is not None for t in totals):
            sums=blank()
            for t in totals: add(sums,t)
            out+='<div class="grid">'+card("İki hesap brüt",cash(sums["grossAmount"]))+card("İki hesap indirim",cash(sums["discountAmount"]),cls="green")+card("İki hesap net",cash(sums["netAmount"]))+'</div>'
        else: out+='<p class="warn">İki hesap toplamı eksik veri nedeniyle gösterilmiyor.</p>'
    for s,o in accounts: out+=section(o,y,m,product,{(yy,mm):records[(s,yy,mm)] for yy,mm in dates},history)
    out+='<footer>Kaynak: GitHub Enhanced Billing REST API. Kısa süreli bellek önbelleği; son planlı rapor Neon’dan okunur.</footer>'
    return reply(start,"200 OK",shell(out+logout))

