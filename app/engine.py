from decimal import Decimal, ROUND_HALF_UP
from collections import defaultdict
from datetime import date
import re

def money(v):
    return int((Decimal(str(v))*100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))

def report(rows):
    groups=defaultdict(lambda: {'budget':0,'actual':0,'sources':[]})
    for r in rows:
        g=groups[(r['period'],r['account'],r['kind'])]; g['budget']+=r['budget']; g['actual']+=r['actual']; g['sources'].append(r['id'])
    return [{'period':k[0],'account':k[1],'kind':k[2],**v,'variance':v['actual']-v['budget'],'favorable':(v['actual']-v['budget'])*(1 if k[2]=='revenue' else -1)} for k,v in sorted(groups.items())]

def forecast(rows):
    periods=defaultdict(lambda: [0,0])
    for r in rows: periods[r['period']][0 if r['kind']=='revenue' else 1]+=r['actual']
    keys=sorted(periods)[-3:]; n=len(keys)
    if not n:return {'method':'trailing mean','periods':[],'revenue':None,'expense':None,'cash_flow_proxy':None}
    rev,exp=[int((Decimal(sum(periods[k][i] for k in keys))/n).quantize(Decimal('1'),rounding=ROUND_HALF_UP)) for i in range(2)]
    return {'method':'trailing mean; operating surplus proxy, not cash flow statement','periods':keys,'revenue':rev,'expense':exp,'cash_flow_proxy':rev-exp}

def reconcile(left,right):
    a={r['reference']:r for r in left}; b={r['reference']:r for r in right}
    return [{'reference':k,'left':a.get(k),'right':b.get(k),'status':'matched' if k in a and k in b and a[k]['amount']==b[k]['amount'] else 'exception'} for k in sorted(a.keys()|b.keys())]

def aging(invoices,as_of):
    result=[]
    for r in invoices:
        days=(as_of-date.fromisoformat(r['due'])).days; balance=r['amount']-r['paid']; bucket='current' if days<=0 else '1-30' if days<=30 else '31-60' if days<=60 else '61-90' if days<=90 else '90+'
        result.append({**r,'balance':balance,'days_overdue':max(days,0),'bucket':bucket})
    return result

def quality(rows):
    issues=[]; seen=set()
    for r in rows:
        key=(r['period'],r['account'],r['kind'])
        if key in seen:issues.append({'id':r['id'],'issue':'duplicate account-period-kind'})
        seen.add(key)
        if r['budget'] and abs(r['actual']-r['budget'])>abs(r['budget'])*0.25:issues.append({'id':r['id'],'issue':'variance above 25% review threshold'})
    return issues
