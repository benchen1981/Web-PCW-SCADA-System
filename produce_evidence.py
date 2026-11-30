"""Rebuild the thesis figures and editable tables from the formal CSV files."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import mean, median
from decimal import Decimal, ROUND_HALF_UP
from PIL import Image, ImageDraw, ImageFont

ROOT=Path(__file__).resolve().parent
DATA=ROOT/'evidence/balanced_32_replay'
PICS=ROOT/'picture'
def rows(name):
    with (DATA/name).open(newline='') as f:
        return list(csv.DictReader(f))
minutes=defaultdict(list)
for r in rows('minutes.csv'):
    minutes[r['case_id'],r['profile']].append(r)
outcomes=rows('outcomes.csv')
groups=rows('groups.csv')
assert len(minutes)==128 and len({m[0]['pt'] for m in minutes.values()})==32
profiles=dict(stationary='固定壓力',cyclic='週期負載',step_load='階梯負載',slow_load='緩慢負載變化')
fontfile=next((p for p in [Path('/System/Library/Fonts/Hiragino Sans GB.ttc'),ROOT/'kaiu.ttf'] if p.exists()))
def font(n):
    return ImageFont.truetype(str(fontfile),n)
BLUE='#174d73'
ORANGE='#a04221'
CLOUD='#e9edf1'
INK='#223344'
def canvas(w,h):
    im=Image.new('RGB',(w,h),'white')
    return im, ImageDraw.Draw(im)
def txt(d,xy,s,n=27,fill=INK,anchor='la'):
    d.text(xy,str(s),font=font(n),fill=fill,anchor=anchor)
def dot(d,x,y,color,r=5):
    d.ellipse((x-r,y-r,x+r,y+r),fill=color)
def save(im,name):
    im.save(PICS/(name+'.png'),dpi=(300,300))
def table(name, caption, headers, data):
    lines=[r'\begin{table}[H]\centering\small',r'\caption{'+caption+r'}\label{tab:'+name+'}',r'\begin{tabular}{'+'l'*min(2,len(headers))+'r'*max(0,len(headers)-2)+r'}\toprule',' & '.join(headers)+r'\\\midrule']
    lines += [' & '.join(map(str,row))+r'\\' for row in data]
    lines += [r'\bottomrule\end{tabular}\end{table}']
    (ROOT/(name+'.tex')).write_text('\n'.join(lines)+'\n')
def figflow():
    im,d=canvas(1440,570)
    def box(x,y,w,h,s):
        d.rounded_rectangle((x,y,x+w,y+h),radius=16,outline=BLUE,width=3,fill='#f2f7fa')
        txt(d,(x+w/2,y+h/2),s,34,anchor='mm')
    def arrow(a,b):
        d.line((a,b),fill=INK,width=4)
        x,y=b
        d.polygon([(x,y),(x-10,y-15),(x+10,y-15)],fill=INK)
    box(390,20,660,70,'各壓力傳送器的 70 分鐘歷史資料')
    arrow((720,90),(720,125))
    box(468,125,504,70,'歷史中位數與近期方向特徵')
    d.line((340,240,1100,240),fill=INK,width=4)
    d.line((720,195,720,240),fill=INK,width=4)
    for x,s,o in [(340,'偏移偵測','偏移事件與方向等級'),(1100,'趨勢預測','趨勢事件與到限時間')]:
        arrow((x,240),(x,285))
        box(x-243,285,486,75,s)
        arrow((x,360),(x,421))
        box(x-243,421,486,75,o)
    save(im,'decisions')
def trajectory(kind,keys):
    im,d=canvas(1480,970)
    for i,key in enumerate(keys):
        rs=minutes[key]
        hi,lo=(float(rs[0][k]) for k in ('hi','lo'))
        start=int(next(r['minute'] for r in rs if r['interval']=='event'))
        end=40 if kind=='gradual' else 18
        section=[r for r in rs if -12<=int(r['minute'])-start<=end]
        left,right,top,bottom=150,1320,95+435*i,382+435*i
        low=min(lo,min(float(r['pressure']) for r in section))-.02
        high=max(hi,max(float(r['pressure']) for r in section))+.02
        xp=lambda m:left+(m+12)*(right-left)/(end+12)
        yp=lambda v:bottom-(v-low)*(bottom-top)/(high-low)
        interval=[int(r['minute'])-start for r in section if r['interval']=='event']
        d.rectangle((xp(0),top,xp(max(interval)+1),bottom),fill='#eaf0f5')
        txt(d,(left,top-45),f'{key[0]}  {rs[0]["expected"]}  ·  {profiles[key[1]]}',31)
        for pl in (lo+.1,lo+.2,lo+.3):
            y=yp(pl)
            d.line((left-8,y,right,y),fill=CLOUD,width=2)
            txt(d,(left-15,y),f'{pl:.2f}',23,anchor='rm')
        for pl,ll in [(hi,'HI'),(lo,'LO')]:
            y=yp(pl)
            d.line((left,y,right,y),fill=ORANGE,width=2)
            txt(d,(right+10,y),f'{ll} {pl:.2f}',25,ORANGE,'lm')
        for t in range(-10,end+1,5 if end<20 else 10):
            x=xp(t)
            d.line((x,bottom,x,bottom+7),fill=INK,width=2)
            txt(d,(x,bottom+15),t,24,INK,'ma')
        txt(d,(36,top+40),'bar',26)
        txt(d,(right,bottom+50),'相對分鐘',26,anchor='ra')
        d.line((left,top,left,bottom,right,bottom),fill=INK,width=2)
        pts=[(xp(int(r['minute'])-start),yp(float(r['pressure']))) for r in section]
        d.line(pts,fill=BLUE,width=4)
        marks=[(r,p) for r,p in zip(section,pts) if r['interval']=='event']
        drift=next((p for r,p in marks if r['drift_proposed']==r['expected']),None)
        trend=next((p for r,p in marks if r['trend_proposed'] and r['proposed_direction']==r['expected']),None)
        if drift: dot(d,*drift,BLUE,9)
        if trend:
            x,y=trend
            d.polygon([(x,y-18),(x-11,y-37),(x+11,y-37)],fill=ORANGE)
    txt(d,(150,933),'實線：壓力　　陰影：事件評估區間　　圓點：首次同向偏移　　三角：首次同向趨勢預警',25)
    save(im,kind)
def delay():
    im,d=canvas(1450,670)
    left,top,right,bottom=145,75,1310,535
    def x(m): return left+m*(right-left)/50
    def y(v): return bottom-v*(bottom-top)
    for i in range(0,6):
        yv=y(i/5)
        d.line((left,yv,right,yv),fill=CLOUD,width=2)
        txt(d,(left-23,yv),i*20,25,anchor='rm')
    for i in range(0,51,10):
        txt(d,(x(i),bottom+18),i,25,anchor='ma')
    txt(d,(left,24),'累積同向偏移命中比例（%）',28)
    txt(d,(right,bottom+58),'事件開始後經過時間（min）',28,anchor='ra')
    for kind,co,label in [('gradual',BLUE,'漸進到限'),('sudden',ORANGE,'未到限的短時間偏移')]:
        delays=[]
        for rs in minutes.values():
            if rs[0]['condition'] != kind: continue
            ev=[r for r in rs if r['interval']=='event']
            first=next((r for r in ev if r['drift_proposed']==r['expected']),None)
            if first: delays.append(int(first['minute'])-int(ev[0]['minute']))
        last=0
        for m in range(51):
            now=sum(v<=m for v in delays)/64
            if m: d.line((x(m-1),y(last),x(m),y(last)),fill=co,width=5)
            d.line((x(m),y(last),x(m),y(now)),fill=co,width=5)
            last=now
        xx=190 if kind=='gradual' else 470
        d.line((xx,635,xx+45,635),fill=co,width=5)
        txt(d,(xx+60,635),f'{label} {len(delays)}/64',27,co,'lm')
    save(im,'drift-delay')
figflow()
trajectory('gradual',[('PCW01-01','stationary'),('PCW01-02','stationary')])
trajectory('sudden',[('PCW01-03','stationary'),('PCW01-04','stationary')])
delay()
names={'proposed':'本研究方法','median_shift':'中位數偏移量','fixed_limit':'固定限值','ols':'普通最小平方法'}
all_groups=[g for g in groups if g['dimension']=='all']
pct=lambda v: str((Decimal(v)*100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))+r'\%' if v else '—'
table('performance','相同評估區間下的事件級比較',['任務','方法','TP','FP','FN','Precision','Recall','F1'],[
    ['偏移' if g['model']=='drift' else '趨勢',names[g['method']],g['tp'],g['fp'],g['fn'],*[pct(g[k]) for k in ('precision','recall','f1')]] for g in all_groups])
def count(pr,condition,model,col):
    return sum(int(r[col]) for r in outcomes if (r['profile'],r['condition'],r['model'],r['method'],r['interval'])==(pr,condition,model,'proposed','event'))
table('profiles','各組實驗的同向輸出與界限內趨勢輸出',['實驗組別','漸進偏移','短時間偏移','漸進趨勢','短時間偏移的趨勢輸出'],[
    [name,*[f'{count(pr,c,m,v)}/16' for c,m,v in [('gradual','drift','tp'),('sudden','drift','tp'),('gradual','trend','tp'),('sudden','trend','fp')]]] for pr,name in profiles.items()])
matched={(r['case_id'],r['profile']):r for r in outcomes if r['model']=='trend' and r['method']=='proposed' and r['tp']=='1'}
ols={(r['case_id'],r['profile']):r for r in outcomes if r['model']=='trend' and r['method']=='ols' and r['tp']=='1'}
def stats(pr=None):
    keys=[k for k in matched if pr is None or pr==k[1]]
    vals=[float(matched[k]['error']) for k in keys]
    return [len(keys),f'{median(float(matched[k]["lead"]) for k in keys):.2f}',f'{mean(vals):.2f}',f'{mean(map(abs,vals)):.2f}',f'{mean(abs(float(ols[k]["error"])) for k in keys):.2f}']
table('paired','同一批命中事件的時間比較（min）',['實驗組別','件數','提前中位數','有號誤差均值','本研究 MAE','對照 MAE'],[
    *[[name,*stats(pr)] for pr,name in profiles.items()],['合計',*stats()]])
samples=[]
for pr in profiles:
    for dr in ('HI','LO'):
        ks=[k for k in sorted(matched) if k[1]==pr and minutes[k][0]['expected']==dr][:2]
        for k in ks:
            r=matched[k]
            lead=float(r['lead'])
            samples.append([k[0],profiles[pr],dr,f'{lead:.0f}',f'{lead+float(r["error"]):.2f}',f'{float(r["error"]):.2f}'])
assert len(samples)<=16
table('cases','實驗組別與方向分層的十六件預警查核（min）',['事件','實驗組別','方向','提前','估計','有號誤差'],samples)

misses=[]
for r in outcomes:
    if (r['model'],r['method'],r['fn'])!=('trend','proposed','1'):
        continue
    rs=minutes[r['case_id'],r['profile']]
    ev=[x for x in rs if x['interval']=='event']
    crosses=int(ev[0]['crossing'])
    reasons={v['reason'] for v in ev}
    misses.append([r['case_id'],profiles[r['profile']],ev[0]['expected'],crosses-int(ev[0]['minute']),
                   sum(v['reason']=='SAME_DIRECTION_N_REQUIRED' for v in ev),
                   sum(v['reason']=='TTL_OUT_OF_RANGE' for v in ev)])
table('misses','十四件未命中事件及到限前原因出現的分鐘數',['事件','實驗組別','限值','到限時刻','同向比值不足','到限時間不符'],misses)
table('loops','按迴路分層的事件結果',['PCW','漸進偏移','短時間偏移','漸進趨勢','短時間偏移的趨勢輸出'],[
    [loop,*[f"{sum(int(r[v]) for r in outcomes if (r['pcw'],r['condition'],r['model'],r['method'],r['interval'])==(loop,c,m,'proposed','event'))}/8" for c,m,v in [('gradual','drift','tp'),('sudden','drift','tp'),('gradual','trend','tp'),('sudden','trend','fp')]]]
    for loop in sorted({r['pcw'] for r in outcomes})])
drcols=[]
for dr in ('HI','LO'):
    for c in ('gradual','sudden'):
        keys={k for k,v in minutes.items() if v[0]['expected']==dr and v[0]['condition']==c}
        selected=[r for r in outcomes if (r['case_id'],r['profile']) in keys and r['interval']=='event' and r['method']=='proposed']
        drcols.append([dr,'漸進到限' if c=='gradual' else '未到限的短時間偏移',len(keys),sum(int(r['tp']) for r in selected if r['model']=='drift'),sum(int(r['tp'] if c=='gradual' else r['fp']) for r in selected if r['model']=='trend')])
table('directions','依事件方向統計兩項判定',['方向','條件','事件數','同向偏移','趨勢輸出'],drcols)

im,d=canvas(1490,670)
left,right,top,bottom=150,1410,90,510
for rate in range(0,101,20):
    y=bottom-(bottom-top)*rate/100
    d.line((left,y,right,y),fill=CLOUD,width=2)
    txt(d,(left-20,y),rate,24,anchor='rm')
txt(d,(left,30),'漸進到限同向趨勢預警比例（%）',28)
for i,(pr,name) in enumerate(profiles.items()):
    x=left+((right-left)/4)*(i+.5)
    hits=count(pr,'gradual','trend','tp')
    y=bottom-(bottom-top)*hits/16
    d.rectangle((x-45,y,x+45,bottom),fill=BLUE)
    txt(d,(x,y-39),f'{hits}/16',26,BLUE,'ma')
    txt(d,(x,bottom+23),name,26,anchor='ma')
txt(d,(right,bottom+65),'實驗條件',27,anchor='ra')
save(im,'trend-by-profile')

im,d=canvas(1500,800)
left,top,right,bottom=165,65,1400,660
x=lambda m:left+m*(right-left)/35
y=lambda v:bottom-v*(bottom-top)/35
for m in range(0,36,5):
    d.line((x(m),top,x(m),bottom),fill=CLOUD,width=2)
    d.line((left,y(m),right,y(m)),fill=CLOUD,width=2)
    txt(d,(x(m),bottom+15),m,24,anchor='ma')
    txt(d,(left-20,y(m)),m,24,anchor='rm')
d.line((x(0),y(0),x(35),y(35)),fill=INK,width=2)
txt(d,(left,16),'首次估計剩餘時間（min）',27)
txt(d,(right,bottom+55),'實際提前時間（min）',27,anchor='ra')
for method,color in [(ols,ORANGE),(matched,BLUE)]:
    for key in matched:
        lv=float(method[key]['lead'])
        value=lv+float(method[key]['error'])
        dot(d,x(lv),y(value),color)
for xl,co,label in [(175,BLUE,'本研究方法'),(475,ORANGE,'普通最小平方法'),(720,INK,'估計等於實際')]:
    dot(d,xl,771,co)
    txt(d,(xl+20,771),label,26,co,'lm')
save(im,'paired-time')

def event_rows(key):
    return [r for r in minutes[key] if r['interval']=='event']
def events_in(keys):
    return [r for r in outcomes if (r['case_id'],r['profile']) in keys and r['interval']=='event']
def evaluations(keys, model, method):
    return [r for r in events_in(keys) if r['model']==model and r['method']==method]
def delay_for(key, field):
    ev=event_rows(key)
    first=next((r for r in ev if r[field]==r['expected']),None)
    return None if first is None else int(first['minute'])-int(ev[0]['minute'])

table('delay-summary','偏移偵測延遲及未命中（僅命中者計算時間）',['條件','方法','命中','未命中','最短','中位數','最長'],[
    [title,n,len(hits),64-len(hits),min(hits),f'{median(hits):.1f}',max(hits)]
    for cat,title in [('gradual','漸進到限'),('sudden','未到限的短時間偏移')]
    for field,n in [('drift_proposed','本研究'),('drift_median','中位數偏移量')]
    if (hits:=[v for k,rs in minutes.items() if rs[0]['condition']==cat if (v:=delay_for(k,field)) is not None])])
table('cross-time','按事件至首次到限的時間分層（min）',['時間','事件數','本研究命中','對照命中','本研究提前中位數'],[
    [f'{start}--{end}',len(keys),len(hit),sum(k in ols for k in keys),
     f'{median(float(matched[k]["lead"]) for k in hit):.1f}' if hit else '—']
    for start,end in [(0,14),(15,19),(20,24),(25,29),(30,45)]
    if (keys:={k for k,rs in minutes.items() if rs[0]['condition']=='gradual'
                and start<=int(rs[0]['crossing'])-int(event_rows(k)[0]['minute'])<=end})
    if (hit:=[k for k in keys if k in matched]) is not None])
table('trend-dir-profile','各組實驗、警報方向及趨勢預警情形',['實驗組別','方向','漸進到限','同向命中','未命中','短時間偏移有輸出'],[
    [label,direction,8,hits,8-hits,negative]
    for pr,label in profiles.items() for direction in ('HI','LO')
    if (keys:={k for k,rs in minutes.items() if k[1]==pr and rs[0]['expected']==direction})
    if (hits:=sum(k in matched for k in keys)) is not None
    if (negative:=sum(int(r['fp']) for r in evaluations(keys,'trend','proposed') if r['condition']=='sudden')) is not None])
def agreement(condition):
    keys={k for k,rs in minutes.items() if rs[0]['condition']==condition}
    pairs=[(delay_for(k,'drift_proposed') is not None,delay_for(k,'drift_median') is not None) for k in keys]
    return [pairs.count((True,True)),pairs.count((True,False)),pairs.count((False,True)),pairs.count((False,False))]
table('agreement','相同事件的偏移命中交叉結果',['條件','均命中','僅本研究','僅中位數偏移量','均未命中'],[
    [name,*agreement(c)] for c,name in [('gradual','漸進到限'),('sudden','未到限的短時間偏移')]])
key=('PCW01-01','stationary')
r=next(r for r in event_rows(key) if r['trend_proposed'] and r['proposed_direction']==r['expected'])
last=int(r['minute'])
items=[x for x in minutes[key] if last-9<=int(x['minute'])<=last]
table('ols-example','PCW01-01 首次同向預警使用的近期壓力（bar）',['時間座標（min）','分鐘索引','壓力'],[
    [i-10,x['minute'],f'{float(x["pressure"]):.7f}'] for i,x in enumerate(items)])
from math import sqrt
values=[float(x['pressure']) for x in items]
b=sum((i-4.5)*v for i,v in enumerate(values))/82.5
a=mean(values)+5.5*b
ex=(float(r['hi'])-a)/b
assert abs(ex-float(r['trend_proposed']))<1e-9
(ROOT/'example-values.tex').write_text(
    rf'\newcommand{{\WorkedSlope}}{{{b:.6f}}}'+'\n'+
    rf'\newcommand{{\WorkedIntercept}}{{{a:.6f}}}'+'\n'+
    rf'\newcommand{{\WorkedTTL}}{{{ex:.2f}}}'+'\n')
miss_key=('PCW02-02','stationary')
miss_ev=event_rows(miss_key)
reason_text={
    'SAME_DIRECTION_N_REQUIRED':'同向比值不足',
    'TTL_OUT_OF_RANGE':'到限時間不符',
    'SLOPE_BELOW_MIN':'斜率低於門檻',
    'FITTED_START_AT_LIMIT':'原點估計已到限',
    'SHIFT_MAGNITUDE_REQUIRED':'偏移量不足',
}
table('miss-sequence','固定壓力事件 PCW02-02 的到限前判定',['事件後分鐘','壓力（bar）','對照估計（min）','模型原因'],[
    [i,f'{float(r["pressure"]):.4f}',f'{float(r["trend_ols"]):.2f}' if r['trend_ols'] else '—',reason_text.get(r['reason'],r['reason'].replace('_',' '))]
    for i,r in enumerate(miss_ev)])

def window_diagram():
    im,d=canvas(1500,580)
    x0,x1,x2,x3=125,1055,1290,1440
    y0,y1=155,295
    d.rectangle((x0,y0,x1,y1),fill='#e7f1f8',outline=BLUE,width=3)
    d.rectangle((x1,y0,x2,y1),fill='#f7e9df',outline=ORANGE,width=3)
    txt(d,((x0+x1)/2,225),'歷史 60 筆',43,anchor='mm')
    txt(d,((x1+x2)/2,225),'近期 10 筆',31,anchor='mm')
    for x,t in [(x0,'t - 70'),(x1,'t - 10'),(x2,'判定時點 t')]:
        d.line((x,y1,x,y1+25),fill=INK,width=3)
        txt(d,(x,y1+45),t,33,anchor='ma')
    txt(d,((x0+x1)/2,432),'中位數 M、歷史兩側計數',34,BLUE,'mm')
    txt(d,((x1+x2)/2,434),'近期計數、偏移量',28,ORANGE,'mm')
    txt(d,((x1+x2)/2,493),'十點壓力直線',28,ORANGE,'mm')
    save(im,'window')
def data_diagram():
    im,d=canvas(1500,600)
    labels=[('每秒取得的壓力與品質','模擬器／或現場量測'),('完成分鐘彙整','紀錄時間與資料品質'),('Historian','讀取該壓力傳送器的歷史資料'),('分鐘判定','分別保存偏移與趨勢'),('SCADA','查詢量測、事件及狀態')]
    for i,(title,sub) in enumerate(labels):
        x=35+(i%3)*505
        if i>=3: x=1080-(i-3)*505
        y=52 if i<3 else 360
        d.rounded_rectangle((x,y,x+380,y+160),radius=15,outline=BLUE,width=4,fill='#f3f7fa')
        txt(d,(x+190,y+56),title,38,anchor='mm')
        txt(d,(x+190,y+111),sub,28,anchor='mm')
    def arrow(x1,y1,x2,y2):
        d.line((x1,y1,x2,y2), fill=INK, width=4)
        if y1==y2:
            direction=1 if x2>x1 else -1
            pp=[(x2,y2),(x2-16*direction,y2+10),(x2-16*direction,y2-10)]
        else:
            pp=[(x2,y2),(x2-10,y2-16),(x2+10,y2-16)]
        d.polygon(pp,fill=INK)
    arrow(415,132,535,132)
    arrow(920,132,1040,132)
    arrow(1270,214,1270,352)
    arrow(1072,440,961,440)
    save(im,'data-path')
window_diagram()
data_diagram()

# Preserve traceability from physical tag to actual formal cases.
tag_rows=[]
for k in sorted({a for a,b in minutes}):
    r=minutes[k,'stationary'][0]
    tag_rows.append([k,r['pt'].split('.',1)[1],r['profile'],r['condition'],r['expected']])
for i in range(2):
    table(f'pt-sample-{i+1}',f'正式入選壓力傳送器及固定事件方向（第 {i+1} 組）',['事件','壓力傳送器編號','條件','方向'],[
        [a,b,'漸進到限' if d=='gradual' else '未到限的短時間偏移',e] for a,b,c,d,e in tag_rows[i*16:(i+1)*16]])

def flow(name, columns):
    im,d=canvas(1550,640)
    for i,(a,b,c) in enumerate(columns):
        x=55+i*385
        for y,label,sub in [(70,a,b),(375,c,'')]:
            d.rounded_rectangle((x,y,x+295,y+134),radius=15,outline=BLUE,width=3,fill='#eff5f8')
            txt(d,(x+147,y+42 if sub else y+67),label,33,anchor='mm')
            if sub:
                txt(d,(x+147,y+91),sub,25,anchor='mm')
        d.line((x+147,205,x+147,362),fill=INK,width=4)
        d.polygon([(x+147,366),(x+138,351),(x+156,351)],fill=INK)
        if i<len(columns)-1:
            d.line((x+297,137,x+376,137),fill=INK,width=4)
            d.polygon([(x+378,137),(x+362,128),(x+362,146)],fill=INK)
    save(im,name)
flow('protocol',[
    ('分層抽樣','八套冷卻水迴路','32 支壓力傳送器'),
    ('設定四組條件','依序產生壓力資料','128 次正式實驗'),
    ('逐分鐘判定','兩項結果各自保存','核對方向與到限'),
    ('整理比較結果','核對來源與分母','製圖與畫面查核'),
])
flow('scada-path',[
    ('現場量測','壓力／流量／差壓','感測器與 PLC'),
    ('資料擷取','SCADA 與歷史資料庫','分鐘量測與品質'),
    ('特徵與推論','依排程執行兩項判定','各自寫入結果'),
    ('警報顯示','SCADA 即時監控','查詢結果與歷程'),
])

# Negative examples with an actual trend output, retaining original direction.
unnecessary=[]
for key,rs in minutes.items():
    if rs[0]['condition']!='sudden':
        continue
    ev=event_rows(key)
    hit=next((r for r in ev if r['trend_proposed']),None)
    if hit:
        unnecessary.append([key[0],profiles[key[1]],hit['proposed_direction'],
                            int(hit['minute'])-int(ev[0]['minute']),f'{float(hit["trend_proposed"]):.2f}'])
table('unexpected','未到限短時間偏移事件的首次趨勢輸出',['事件','實驗組別','預警方向','事件後分鐘','預估到限（min）'],unnecessary)

import sys
sys.path.insert(0, str(ROOT / "experiments"))
from run_baseline_benchmark import EVENT_START, build_topology, pressure_inputs

case_key="PCW01-01"
tag=minutes[case_key,"stationary"][0]["pt"]
sensor=next(item for item in build_topology()[2] if item.tag_id == tag)
example=dict(sensor=sensor, direction="up", duration=32, case_type="gradual")
input_rows=[]
im,d=canvas(1450,1010)
for index,(pr,title) in enumerate(profiles.items()):
    pressures=pressure_inputs(example,pr)[:EVENT_START]
    rs=[r for r in minutes[case_key,pr] if r['interval']=='pre']
    assert all(pressures[int(r['minute'])]==float(r['pressure']) for r in rs)
    input_rows.extend(dict(case=case_key,tag=tag,profile=pr,minute=i,pressure=value)
                      for i,value in enumerate(pressures))
    offsets=[value-sensor.limits.baseline for value in pressures]
    left,top,right,bottom=165,70+225*index,1350,200+225*index
    x=lambda m:left+m*(right-left)/(EVENT_START-1)
    y=lambda v:bottom-(v+.025)*(bottom-top)/.05
    txt(d,(left,top-40),title,33)
    txt(d,(right,top-40),f'最大值減最小值 {max(offsets)-min(offsets):.4f} bar',24,anchor='ra')
    for v in (-.02,0,.02):
        d.line((left,y(v),right,y(v)),fill=CLOUD,width=2)
        txt(d,(left-12,y(v)),f'{v:.2f}',23,anchor='rm')
    d.line([(x(i),y(v)) for i,v in enumerate(offsets)],fill=BLUE,width=4)
    for minute in (0,20,40,60,80,89):
        d.line((x(minute),bottom,x(minute),bottom+5),fill=INK,width=2)
        txt(d,(x(minute),bottom+6),minute,23,anchor='ma')
txt(d,(165,960),'縱軸：相對參考壓力（bar）',25)
txt(d,(1350,960),'橫軸：分鐘索引',25,anchor='ra')
save(im,'conditions')
with (ROOT/'evidence/figure3-inputs.csv').open('w',newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=list(input_rows[0]))
    writer.writeheader()
    writer.writerows(input_rows)


im,d=canvas(1550,640)
def path_box(x,y,t,sub):
    d.rounded_rectangle((x,y,x+375,y+127),radius=15,outline=BLUE,fill='#eff5f8',width=3)
    txt(d,(x+187,y+42),t,36,anchor='mm')
    txt(d,(x+187,y+87),sub,27,anchor='mm')
def path_arrow(x,y,xx,yy):
    d.line((x,y,xx,yy),fill=INK,width=4)
    if x!=xx:
        left=1 if xx>x else -1
        head=[(xx,yy),(xx-16*left,yy-10),(xx-16*left,yy+10)]
    else:
        head=[(xx,yy),(xx-10,yy-16),(xx+10,yy-16)]
    d.polygon(head,fill=INK)
for x,y,t,sub in [
    (65,30,'現場感測器','壓力／流量／差壓'),
    (585,30,'PLC','訊號轉換與傳輸'),
    (1105,30,'SCADA','即時監控與量測紀錄'),
    (1105,295,'歷史資料庫','分鐘資料擷取及品質檢查'),
    (585,295,'特徵計算與模型判定','兩項結果各自留存'),
    (65,295,'SCADA 預測警報','顯示偏移與趨勢事件'),
]:
    path_box(x,y,t,sub)
for edge in [(450,94,573,94),(970,94,1093,94),(1293,168,1293,282),
             (1093,358,971,358),(573,358,450,358)]:
    path_arrow(*edge)
save(im,'scada-path')

im,d=canvas(1550,650)
for i,(title,lines) in enumerate([
    ('抽樣與設定',('八套迴路各抽四支','四組實驗共 128 次')),
    ('逐分鐘執行',('只讀取判定前資料','各自保存兩項結果')),
    ('事後核對',('事件起點與首次輸出','後續量測確認是否到限')),
]):
    x=65+i*520
    path_box(x,95,title,lines[0])
    txt(d,(x+187,282),lines[1],30,anchor='mm')
    if i<2:
        path_arrow(x+388,159,x+505,159)
d.rounded_rectangle((1095,411,1480,550),radius=15,outline=BLUE,width=3,fill='#eff5f8')
txt(d,(1289,480),'統計圖表與 SCADA 查核',30,anchor='mm')
path_arrow(1289,315,1289,398)
save(im,'protocol')

im,d=canvas(1450,480)
check=('PCW01-01','stationary')
record=matched[check]
observed=next(r for r in event_rows(check) if r["proposed_direction"]==r["expected"] and r["trend_proposed"])
event_index=int(event_rows(check)[0]["minute"])
relative=int(observed["minute"])-event_index
cross=int(observed["crossing"])-event_index
for index,(title,lines) in enumerate([
    ('逐分鐘紀錄', (f'首次同向預警：第 {relative} 分鐘',f'估計剩餘時間：{float(observed["trend_proposed"]):.2f} 分鐘')),
    ('各次實驗的時間計算', (f'實際到限：第 {cross} 分鐘',f'實際提前：{float(record["lead"]):.0f} 分鐘')),
    ('SCADA 趨勢畫面', ('選擇 PCW01-01', '實驗組別選擇固定壓力')),
]):
    x=42+465*index
    d.rounded_rectangle((x,122,x+398,380),radius=16,outline=BLUE,width=3,fill='#eff5f8')
    txt(d,(x+199,173),title,36,anchor='mm')
    for i,line in enumerate(lines):
        txt(d,(x+199,245+65*i),line,27,anchor='mm')
    if index < 2:
        d.line((x+402,251,x+452,251),fill=INK,width=4)
        d.polygon([(x+452,251),(x+437,241),(x+437,261)],fill=INK)
txt(d,(725,55),f'{check[0]}  ·  {observed["pt"]}  ·  固定壓力',32,anchor='mm')
save(im,'trace-example')
