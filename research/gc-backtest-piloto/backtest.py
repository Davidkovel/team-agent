"""AMG independent GC pilot, not 044. Usage: python3 backtest.py source.zip."""
import csv, io, sys, zipfile
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from pathlib import Path
COSTS=(3,6,12)   # ticks charged once per complete trade
SPLIT='2026-11-23'
def tick(s):
    v=Decimal(s)*10
    if v!=int(v): raise ValueError(f'not a GC tick: {s}')
    return int(v)
def load(path):
    days=defaultdict(dict)
    with zipfile.ZipFile(path) as z, z.open('GC_1min_sample.csv') as f:
        for x in csv.DictReader(io.TextIOWrapper(f)):
            ts=datetime.fromisoformat(x['timestamp'])
            assert ts.second==0
            d=days[ts.date().isoformat()]; m=ts.hour*60+ts.minute
            o,h,l,c=[tick(x[k]) for k in ('open','high','low','close')]
            assert m not in d and l<=min(o,c)<=max(o,c)<=h
            d[m]=o,h,l,c
    return days
def simulate(d, mode):
    if any(m not in d for m in range(500,691)): return 'dados_incompletos',None
    hi=max(d[m][1] for m in range(500,530)); lo=min(d[m][2] for m in range(500,530))
    mid=(hi+lo)//2
    first=next((m for m in range(530,690) if d[m][3]>hi or d[m][3]<lo),None)
    if first is None: return 'sem_rompimento',None
    side=1 if d[first][3]>hi else -1
    t=first
    if mode=='Reteste':
        t=next((m for m in range(first+1,min(first+21,690)) if (d[m][2]<=hi<d[m][3] if side==1 else d[m][1]>=lo>d[m][3])),None)
        if t is None: return 'sem_reteste',None
    e=t+1
    if e>=690: return 'fora_do_horario',None
    en=d[e][0]
    risk=side*(en-mid)
    if risk<=0: return 'abertura_para_la_do_stop',None
    tp=en+side*((3*risk+1)//2)
    for m in range(e,690):
        o,h,l,c=d[m]
        if side*(o-mid)<=0: return 'stop_gap',(side,e,en,risk,tp,m,o,side*(o-en))
        if (l<=mid if side==1 else h>=mid):
            why='stop_e_alvo_mesma_vela' if (h>tp if side==1 else l<tp) else 'stop'
            return why,(side,e,en,risk,tp,m,mid,side*(mid-en))
        if (h>tp if side==1 else l<tp):
            return 'alvo',(side,e,en,risk,tp,m,tp,side*(tp-en))
    out=d[690][0]
    return 'fim_sessao',(side,e,en,risk,tp,690,out,side*(out-en))
def hh(m): return f'{m//60:02d}:{m%60:02d}'
def rows(days):
    for date,d in sorted(days.items()):
        if datetime.fromisoformat(date).weekday()>=5: continue
        period='A' if date<SPLIT else 'B'
        for mode in ('Rompimento','Reteste'):
            reason,result=simulate(d,mode)
            row=dict(data_NY=date,periodo=period,modelo=mode,resultado=reason)
            if result:
                s,e,en,r,tp,m,out,net=result
                row.update(lado=('long' if s==1 else 'short'),entrada_NY=hh(e),saida_NY=hh(m),entrada=en/10,alvo=tp/10,saida=out/10,risco_ticks=r,bruto_ticks=net)
                row.update({f'liquido_R_{k}t':round((net-k)/r,6) for k in COSTS})
            yield row
if __name__=='__main__':
    data=load(sys.argv[1])
    results=list(rows(data))
    fields=list(dict.fromkeys(k for row in results for k in row))
    with Path('operacoes.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(results)
    print(sum(map(len,data.values())), 'barras totais')
    for p in ('A','B','Total'):
        for m in ('Rompimento','Reteste'):
            sub=[r for r in results if r['modelo']==m and (p=='Total' or r['periodo']==p)]
            valid=[r for r in sub if 'risco_ticks' in r]
            key='liquido_R_6t'; curve=peak=dd=0
            for r in valid:
                curve+=r[key];peak=max(peak,curve);dd=max(dd,peak-curve)
            print(p,m,'sessões/testadas/execuções positivas',len(sub),len(valid),sum(r[key]>0 for r in valid),'total R (3/6/12t)',*[round(sum(r[f'liquido_R_{k}t'] for r in valid),2) for k in COSTS],'drawdown 6t',round(dd,2))
