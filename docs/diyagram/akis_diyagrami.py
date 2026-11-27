"""Akış diyagramını (docs/SQLScout_akis_TR.png) üretir.

Kullanım (proje kökünden):
  python3 docs/diyagram/akis_diyagrami.py
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu \
    --hide-scrollbars --force-device-scale-factor=2 --window-size=1960,1930 \
    --screenshot=docs/SQLScout_akis_TR.png "file://$PWD/docs/diyagram/flow.html"

Kutular node(), oklar arrow(), ok etiketleri label() ile çizilir. Koordinatlar CSS pikseli.
Diyagram değişirse docs/AGENTIC_FLOW.md ile tutarlı tutulmalı (adım numaraları dahil).
"""
import os
HTML_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'flow.html')
import html as H

W, HGT = 1960, 1930
LX = [50, 426, 802, 1178, 1554]; LW = 364
C = {
 'agent':   ('#2f6db5', '#e8f0fb', '#f3f7fd'),
 'harness': ('#2e7d55', '#e6f3ec', '#f2f8f4'),
 'db':      ('#b8323a', '#fbe5e6', '#fcf3f3'),
 'evaluation': ('#0e7490', '#e0f2f7', '#f1f8fb'),
 'decision':('#6a45b8', '#f0eafa', None),
 'io':      ('#333333', '#ffffff', None),
 'offline': ('#777777', '#f2f2f2', None),
}
ARROW = {'k':'#333333','b':'#2f6db5','p':'#6a45b8','t':'#0e7490','g':'#888888'}
svg, divs = [], []

def lane_headers():
    heads = [
     ('agent','AGENT MODEL','varsayılan Qwen3.5-0.8B · hedef Qwen3.5-4B',
      '<b>Şimdi:</b> eğitilmemiş. <b>İleride:</b> harness içinde, experience log\'la eğitim (yöntem açık)',
      '<b>Rolü:</b> hangi tool\'u çağıracağına karar verir: değer arar, SQL dener, sonuca bakar, düzeltir. Küçük ya da büyük bir model olabilir'),
     ('harness','HARNESS (LLM yok)','düz Python',
      'Context preparation, search_values, pre-check, sonucu metne çevirme, final check, durma kararı',
      '<b>Guardrail\'ler:</b> okunamayan çağrı reddedilir · aynı çağrı tekrarı yok · uzun sonuç kırpılır · budget azalınca submit hatırlatması'),
     ('db','GERÇEK VERİTABANI','SQLite, salt okunur',
      '<i>execute_sql</i> tool\'u olarak sunulur',
      '<b>Kural:</b> gönderilen her cevap gerçekten çalıştırılmış olur'),
     ('evaluation','EVALUATION MODEL','varsayılan Nemotron 3 Ultra · hedef Qwen3.6-27B',
      'Submit edilen her cevabı ayrı ve temiz bir context\'te değerlendirir: önce sütunlar, sonra satırlar',
      '<b>Rolü:</b> cevabı gerekçesiyle onaylar ya da reddeder. Agent model\'den büyük de olabilir, aynı model de'),
    ]
    for x,(k,t,s,a,b) in zip([LX[0],LX[2],LX[3],LX[4]],heads):
        stroke,fill,bg=C[k]
        svg.append(f'<rect x="{x}" y="130" width="{LW}" height="1530" rx="14" fill="{bg}" stroke="{stroke}" stroke-opacity="0.35" stroke-width="1.5"/>')
        svg.append(f'<rect x="{x}" y="130" width="{LW}" height="215" rx="14" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')
        divs.append(f'<div class="hd" style="left:{x+14}px;top:142px;width:{LW-28}px">'
                    f'<div class="ht" style="color:{stroke}">{t}</div><div class="hs" style="color:{stroke}">{s}</div>'
                    f'<p>{a}</p><p>{b}</p></div>')

def node(x,y,w,h,kind,title,body='',shape='rect',dashed=False,tsize=19):
    stroke,fill,_=C[kind]
    if kind in ('io',): fill='#ffffff'
    da=' stroke-dasharray="8 6"' if dashed else ''
    f = '#ffffff' if dashed and kind in ('agent','harness','db') else fill
    if shape=='rect':
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{f}" stroke="{stroke}" stroke-width="2.5"{da}/>')
    elif shape=='pill':
        svg.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{h/2}" fill="#fff" stroke="{stroke}" stroke-width="2.5"/>')
    elif shape=='hex':
        d=26
        pts=f'{x+d},{y} {x+w-d},{y} {x+w},{y+h/2} {x+w-d},{y+h} {x+d},{y+h} {x},{y+h/2}'
        svg.append(f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="2.5"/>')
    elif shape=='cyl':
        e=14
        svg.append(f'<path d="M{x},{y+e} A{w/2},{e} 0 0 1 {x+w},{y+e} L{x+w},{y+h-e} A{w/2},{e} 0 0 1 {x},{y+h-e} Z" fill="{fill}" stroke="{stroke}" stroke-width="2.5" stroke-dasharray="8 6"/>')
        svg.append(f'<path d="M{x},{y+e} A{w/2},{e} 0 0 0 {x+w},{y+e}" fill="none" stroke="{stroke}" stroke-width="2.5" stroke-dasharray="8 6"/>')
    tc = stroke if kind!='io' else '#222'
    pad = 34 if shape=='hex' else 12
    top = 22 if shape=='cyl' else 0
    divs.append(f'<div class="nd" style="left:{x+pad}px;top:{y+top}px;width:{w-2*pad}px;height:{h-top}px">'
                f'<div class="nt" style="color:{tc};font-size:{tsize}px">{title}</div>'
                + (f'<div class="nb">{body}</div>' if body else '') + '</div>')

def arrow(pts,c='k',dashed=False,w=2.5):
    p=' '.join(f'{a},{b}' for a,b in pts)
    da=' stroke-dasharray="7 6"' if dashed else ''
    svg.append(f'<polyline points="{p}" fill="none" stroke="{ARROW[c]}" stroke-width="{w}"{da} marker-end="url(#m{c})"/>')

def label(x,y,text,c='k',dashed=False,bold=False):
    col=ARROW[c]; bs='dashed' if dashed else 'solid'
    fw='600' if bold else '500'
    divs.append(f'<div class="lb" style="left:{x}px;top:{y}px;color:{col};border:1.5px {bs} {col}aa;font-weight:{fw}">{text}</div>')

lane_headers()
# --- online flow ---
node(70,362,320,80,'io','Kullanıcı sorusu','ör. “2025’te en çok iade edilen kategori hangisi?”',shape='pill',tsize=18)
node(822,350,324,124,'harness','Context preparation','Soru + evidence · şema, açıklamalar, bağlantılar · column profile\'ları · benzer 3 çözülmüş soru (memory)',tsize=17)
arrow([(390,402),(818,402)],'k'); label(604,402,'soru','k')
arrow([(984,474),(984,487),(300,487),(300,496)],'b'); label(640,487,'başlangıç bağlamı','b')

node(70,500,320,910,'agent','','')
divs.append('''<div class="ag" style="left:86px;top:690px;width:290px">
<div class="agt">Agent loop</div>
<ul><li>Mevcut durumu düşün</li><li>TEK bir tool call seç</li>
<li>Sırayı kendisi seçer: değer ara, veriyi keşfet ya da bir sorgu dene</li>
<li>Gerçek sonuca bak, gerekirse düzelt</li>
<li>Soruyu cevaplayan SQL\'i <i>submit</i> et</li></ul>
<p>Budget: en fazla 10 tool call</p></div>''')

node(822,546,324,118,'harness','search_values','Adım 1\'in göstermediği bir değerin yazılışı ve sütunu · bulunamazsa kelimeler tek tek',tsize=19)
arrow([(390,584),(818,584)],'k'); label(606,584,'search_values','k')
arrow([(822,630),(394,630)],'b'); label(606,630,'değerin yazılışı','b')

node(822,700,324,140,'harness','Pre-check (sırayla)','1. Salt okuma mı?<br>2. Sözdizimi, tablo, sütun (EXPLAIN); hata notu tabloların gerçek sütunlarını gösterir<br>3. Daha önce çalıştı mı (cache)?',tsize=18)
arrow([(390,724),(818,724)],'k'); label(606,724,'execute_sql isteği','k')
arrow([(822,812),(394,812)],'b'); label(606,812,'kontrol hatası ya da cache\'ten sonuç','b')

node(1226,700,296,92,'db','execute_sql','Sorguyu çalıştırır, salt okunur',tsize=19)
arrow([(1146,746),(1222,746)],'k'); label(1186,746,'çalıştır','k')

node(822,900,324,104,'harness','Sonuç','En fazla 20 satır · boş ya da yalnızca 0/NULL ise: değerin yazılışını <i>search_values</i> ile kontrol et',tsize=18)
arrow([(1440,792),(1440,950),(1150,950)],'k')
arrow([(822,976),(394,976)],'b'); label(606,976,'gerçek sonuç','b')

node(822,1036,324,128,'decision','Final check','1. Hatasız çalışıyor mu · 2. evaluation model doğru buluyor mu',shape='hex',tsize=18)
arrow([(390,1076),(818,1076)],'k'); label(606,1076,'submit','k')
arrow([(822,1130),(394,1130)],'p'); label(606,1130,'yanlış ya da hata → gerekçe notu','p')

node(1574,1040,324,110,'evaluation','Evaluation model','Bağlamı (memory örnekleri olmadan), SQL\'i ve sonucu görür; JSON: önce gerekçe, sonra karar',tsize=19)
arrow([(1146,1076),(1570,1076)],'t',w=3); label(1360,1076,'bağlam + SQL + sonuç','t')
arrow([(1574,1126),(1150,1126)],'t',w=3); label(1360,1126,'karar + gerekçe','t')

node(1222,1200,300,100,'io','Cevap','<i>ok</i> · kabul edilmediyse <i>fallback</i><br>submit edilen SQL yoksa <i>no_answer</i>',shape='pill',tsize=20)
arrow([(1100,1164),(1100,1250),(1218,1250)],'p'); label(1100,1205,'geçti','p')

node(822,1290,324,116,'harness','Durma → fallback answer','Submit edilen ve hatasız çalışan son SQL (<i>fallback</i>), yoksa <i>no_answer</i>',tsize=18)
arrow([(900,1164),(900,1286)],'p'); label(900,1225,'2 kez geçmedi','p')
arrow([(390,1348),(818,1348)],'p'); label(606,1348,'3 tekrar · budget bitti · model hatası','p')
arrow([(1146,1348),(1372,1348),(1372,1304)],'p')

# experience log: her soru bitince bütün konuşma yazılır; agent model ileride bununla eğitilir
node(1600,1500,270,100,'offline','Experience log + memory','her soru: bütün konuşma, cevap, doğru mu',shape='cyl',tsize=18)
arrow([(1522,1250),(1560,1250),(1560,1550),(1596,1550)],'g',dashed=True)
# memory: sonraki soruların adım 1'i en benzer 3 çözülmüş soruyu buradan alır
arrow([(1870,1550),(1920,1550),(1920,412),(1150,412)],'g',dashed=True); label(1640,412,'sonraki sorular: benzer 3 çözülmüş soru','g',dashed=True)
node(70,1500,320,100,'agent','Agent model eğitimi (ileride)','SFT, RL ya da distillation (on/off-policy, self); biri ya da birleşimi · karar verilmedi · yalnızca train kayıtları',dashed=True,tsize=18)
arrow([(1735,1600),(1735,1690),(230,1690),(230,1604)],'g',dashed=True); label(980,1690,'eğitim verisi','g',dashed=True)

# step badges
for (bx,by,n) in [(84,362,1),(822,350,1),(70,500,2),(822,546,3),(462,724,4),(822,700,5),(1226,700,6),(822,900,6),(848,1036,7),(1574,1040,7),(822,1290,8)]:
    divs.append(f'<div class="bd" style="left:{bx-17}px;top:{by-17}px">{n}</div>')
# legend
ly=1750
items=[('k','Tool call',False),('b','Agent\'a dönen observation',False),('p','Karar sonucu',False),('t','Evaluation model',False),('g','Soru bittikten sonra',True)]
x=66
for c,t,d in items:
    arrow([(x,ly),(x+56,ly)],c,dashed=d)
    divs.append(f'<div class="lg" style="left:{x+70}px;top:{ly-13}px">{t}</div>')
    x+=360
divs.append('''<div class="idea" style="left:66px;top:1790px;width:1830px"><b>Ana fikir:</b> agent model hangi tool\'u kullanacağına kendisi karar verir: değer arar, SQL dener, gerçek sonuca bakar, düzeltir. Cevap olarak seçtiği SQL\'i submit eder; cevap final check\'ten geçer, evaluation model onu gerekçesiyle değerlendirir ve gönderilen her şey gerçekten çalıştırılmış olur. Reddedilen cevabın gerekçesi agent\'a döner; final check 2 kez geçmezse, aynı çağrı 3 kez tekrarlanırsa ya da budget biterse agent durur ve fallback answer döner. Her sorunun bütün konuşması experience log\'a yazılır; agent model ileride bununla eğitilir. Cevabı memory\'ye de girer: sonraki benzer sorular onu örnek olarak görür.</div>''')

markers=''.join(f'<marker id="m{k}" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{v}"/></marker>' for k,v in ARROW.items())
page=f'''<!doctype html><html><head><meta charset="utf-8"><style>
*{{box-sizing:border-box}} body{{margin:0;background:#fff;font-family:"Inter",-apple-system,"Helvetica Neue",Arial,sans-serif;color:#222}}
#c{{position:relative;width:{W}px;height:{HGT}px}}
svg{{position:absolute;left:0;top:0}}
.title{{position:absolute;left:50px;top:26px;font-size:33px;font-weight:800;color:#1b1b1b}}
.sub{{position:absolute;left:50px;top:76px;font-size:19px;color:#555}}
.hd{{position:absolute}} .ht{{font-weight:800;font-size:19px;letter-spacing:.2px}} .hs{{font-weight:600;font-size:17px;margin-top:3px}}
.hd p{{margin:9px 0 0;font-size:14.5px;line-height:1.4;color:#333}}
.nd{{position:absolute;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}}
.nt{{font-weight:700}} .nb{{font-size:15px;line-height:1.38;color:#333;margin-top:4px}}
.ag{{position:absolute}} .agt{{font-size:24px;font-weight:700;color:#2f6db5;text-align:center;margin-bottom:12px}}
.ag ul{{margin:0;padding-left:22px;font-size:17px;line-height:1.55;color:#222}} .ag li{{margin-bottom:6px}}
.ag p{{font-size:17px;margin:14px 0 0 0;color:#222}}
.lb{{position:absolute;transform:translate(-50%,-50%);background:#fff;border-radius:7px;padding:3px 9px;font-size:14.5px;white-space:nowrap}}
.bd{{position:absolute;width:34px;height:34px;border-radius:17px;background:#1f1f1f;color:#fff;font-weight:800;font-size:17px;display:flex;align-items:center;justify-content:center;border:2.5px solid #fff;box-shadow:0 0 0 1px #1f1f1f}}
.lg{{position:absolute;font-size:18px;color:#333}}
.idea{{position:absolute;background:#f5f5f5;border-left:5px solid #6a45b8;padding:14px 18px;font-size:17px;line-height:1.5;color:#222}}
</style></head><body><div id="c">
<svg width="{W}" height="{HGT}"><defs>{markers}</defs>{''.join(svg)}</svg>
<div class="title">SQLScout: agent loop, final check ve memory ile agentic Text-to-SQL</div>
<div class="sub">Tek bir kullanıcı sorusu için olanlar. Her sütun bir bileşendir; numaralar AGENTIC_FLOW.md'deki adımlardır.</div>
{''.join(divs)}
</div></body></html>'''
open(HTML_PATH,'w',encoding='utf-8').write(page)
print('yazıldı:', HTML_PATH)
