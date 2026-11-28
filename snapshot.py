"""Render a privately supplied billing snapshot, never fetch GitHub."""
import os,json
from decimal import Decimal
from urllib.parse import parse_qs
from dashboard import esc,cash,card,table,chart,change,share,options
def render_snapshot(env):
    data=json.loads(os.environ["BILLING_SNAPSHOT"])
    q=parse_qs(env.get("QUERY_STRING","")[:500])
    selected=q.get("month",["2026-11"])[0]
    if selected not in data: selected=sorted(data)[-1]
    keys=sorted(data)
    i=keys.index(selected)
    old=data[keys[i-1]] if i else None
    cur=data[selected]
    D=lambda x: Decimal(str(x))
    gross=D(cur["gross"]); discount=D(cur["discount"]); net=D(cur["net"])
    oldgross=D(old["gross"]) if old else None
    out='<header><div><small>GITHUB · KİŞİSEL FİNANS PANELİ</small><h1>GitHub Cost Tracker</h1><small>985 hesabı · geçmiş kullanım analizi</small></div><span class="warn">Önizleme · manuel veriler</span></header>'
    out+='<form method="get"><label>Hesap<select disabled><option>985</option><option>AFK · bağlı değil</option></select></label><label>Ay<select name="month">'+options([(k,k) for k in reversed(keys)],selected)+'</select></label><button>Göster</button></form>'
    out+='<p class="muted">Paylaştığın GitHub faturalandırma ekranlarının anlık kayıtları. Canlı API çağrısı yok. Kasım tamamlanmamış dönemdir.</p><div class="grid">'
    out+=card("Brüt kullanım",cash(gross),"Önceki ay: "+cash(oldgross))+card("Toplam indirim",cash(discount),share(discount,gross),"green")+card("Ödenecek ölçümlenen tutar",cash(net),"İndirim sonrası","green" if net==0 else "warn")+card("Aylık kullanım değişimi",change(gross,oldgross),"Önceki kayıtlı aya göre")+'</div>'
    out+='<section><h2>Ücretsiz kota durumu</h2><div class="grid">'
    for label,key,unit,limit in [("Compute","compute","$",D(12)),("Actions Storage","storage"," GB",D("0.5"))]:
        used=D(cur[key]); value=share(used,limit)
        fmt=lambda n: cash(n) if unit=="$" else str(n)+unit
        out+=card(label,value,fmt(used)+" kullanıldı / "+fmt(limit-used)+" kaldı","green" if used<limit*D("0.8") else "warn")
    out+='</div></section><section><h2>Aylık kullanım trendi</h2>'+chart([(k,D(data[k]["gross"])) for k in keys])
    out+=table(["Ay","Brüt kullanım","İndirim","Net","Compute doluluk","Depolama doluluk"],[(k,cash(D(data[k]["gross"])),cash(D(data[k]["discount"])),cash(D(data[k]["net"])),share(D(data[k]["compute"]),D(12)),share(D(data[k]["storage"]),D("0.5"))) for k in keys])
    out+='<div class="grid">'+card("Kayıtlı aylar toplam brüt",cash(sum(D(data[k]["gross"]) for k in keys)))+card("Toplam indirim",cash(sum(D(data[k]["discount"]) for k in keys)),cls="green")+card("Toplam net",cash(sum(D(data[k]["net"]) for k in keys)))+'</div></section>'
    out+='<section><h2>Proje bazında kullanım</h2>'
    rows=[]
    oldrepos=old["repos"] if old else {}
    for name,value in sorted(cur["repos"].items(),key=lambda x:-D(x[1])):
        a=D(value); b=D(oldrepos[name]) if name in oldrepos else None
        rows.append((name,cash(a),share(a,gross),cash(b),change(a,b)))
    out+=table(["Proje","Brüt kullanım","Toplamdaki payı","Önceki ay","Değişim"],rows)
    out+='<p class="muted">GitHub ekranında görünen yuvarlanmış proje tutarları; toplamla küçük fark oluşabilir. “Diğer” toplu kayıttır. Proje bazında net maliyet ve günlük detay paylaşılmadığı için gösterilmiyor.</p></section>'
    return out+'<footer>Önizleme modu · 985 hesabı · Veri yalnız özel Render ortam değişkeninden okunur. AFK ve canlı API daha sonra bağlanır.</footer>'
