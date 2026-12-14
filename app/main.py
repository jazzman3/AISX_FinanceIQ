import os,sqlite3,json,hashlib,secrets,hmac,uuid
from datetime import date,datetime,timezone
from decimal import Decimal, ROUND_HALF_UP
from contextlib import contextmanager
from typing import Literal, Annotated
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, field_validator, ConfigDict
from .engine import report,forecast,reconcile,aging,quality

app=FastAPI(title='AISX FinanceIQ',version='1.0.0')
Role=Literal['admin','analyst','approver','viewer']
Money=Annotated[int,Field(ge=0,le=10**14)]
Short=Annotated[str,Field(min_length=1,max_length=150)]
class Strict(BaseModel): model_config=ConfigDict(extra='forbid')
class Ledger(Strict):
    period: Annotated[str,Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')]; account:Short; kind:Literal['revenue','expense']; budget:Money; actual:Money
class Invoice(Strict):
    reference:Short; party:Short; direction:Literal['AP','AR']; amount:Money; paid:Money=0; due:date
class Transaction(Strict):
    reference:Short; side:Literal['ledger','bank']; amount:Annotated[int,Field(ge=-10**14,le=10**14)]
class CloseTask(Strict):
    name:Short; period:Annotated[str,Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')]; due:date
class Adoption(Strict):
    period:Annotated[str,Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')]; workflow:Short; eligible:Annotated[int,Field(gt=0,le=1000000)]; active:Annotated[int,Field(ge=0,le=1000000)]; cost:Money; verified_benefit:Money
class Credential(Strict):
    name:Short; role:Role
class Scenario(Strict):
    revenue_change_pct:float=Field(ge=-100,le=1000); expense_change_pct:float=Field(ge=-100,le=1000)
class Decision(Strict):
    decision:Literal['approved','rejected']; reason:Annotated[str,Field(min_length=3,max_length=1000)]
class Import(Strict):
    provider:Literal['pigment','omni']; source_reference:Short; rows:list[Ledger]=Field(min_length=1,max_length=1000)

def now():return datetime.now(timezone.utc).isoformat()
def digest(v):return hashlib.sha256(v.encode()).hexdigest()
@contextmanager
def db():
    c=sqlite3.connect(os.getenv('FINANCEIQ_DB','financeiq.db'),timeout=10);c.row_factory=sqlite3.Row
    try:
        c.execute('PRAGMA busy_timeout=10000');c.execute('PRAGMA journal_mode=WAL');c.execute('BEGIN IMMEDIATE')
        c.execute('CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, name TEXT, role TEXT, token TEXT UNIQUE, revoked INTEGER DEFAULT 0)')
        c.execute('CREATE TABLE IF NOT EXISTS records (id TEXT PRIMARY KEY, type TEXT, data TEXT, owner TEXT, status TEXT, created TEXT)')
        c.execute('CREATE TABLE IF NOT EXISTS audit (seq INTEGER PRIMARY KEY AUTOINCREMENT, actor TEXT, action TEXT, target TEXT, stamp TEXT, prev TEXT, hash TEXT)')
        token=os.getenv('FINANCEIQ_BOOTSTRAP_TOKEN','')
        if len(token)>=32 and not c.execute('SELECT 1 FROM users LIMIT 1').fetchone():c.execute('INSERT INTO users(id,name,role,token) VALUES (?,?,?,?)',('bootstrap','Administrator','admin',digest(token)))
        yield c;c.commit()
    except BaseException:c.rollback();raise
    finally:c.close()
def actor(authorization:str=Header(default='')):
    if not authorization.startswith('Bearer '):raise HTTPException(401,'Bearer token required')
    with db() as c:r=c.execute('SELECT id,name,role FROM users WHERE token=? AND revoked=0',(digest(authorization[7:]),)).fetchone()
    if not r:raise HTTPException(401,'Invalid credential')
    return dict(r)
def require(u,*roles):
    if u['role'] not in roles:raise HTTPException(403,'Permission denied')
def audit(c,u,action,target):
    prev=c.execute('SELECT hash FROM audit ORDER BY seq DESC LIMIT 1').fetchone();prev=prev[0] if prev else '0'*64;stamp=now();raw=json.dumps([u['id'],action,target,stamp,prev],separators=(',',':'));c.execute('INSERT INTO audit(actor,action,target,stamp,prev,hash) VALUES (?,?,?,?,?,?)',(u['id'],action,target,stamp,prev,digest(raw)))
def get(c,t):return [{**json.loads(r['data']),'id':r['id'],'owner':r['owner'],'status':r['status'],'created':r['created']} for r in c.execute('SELECT * FROM records WHERE type=? ORDER BY created,id',(t,))]
def add(c,t,d,u,status='recorded'):
    ident=str(uuid.uuid4());c.execute('INSERT INTO records VALUES (?,?,?,?,?,?)',(ident,t,json.dumps(d),u['id'],status,now()));audit(c,u,'create:'+t,ident);return ident

def unique(rows,fields,d):
    if any(all(r[k]==d[k] for k in fields) for r in rows):raise HTTPException(409,'Duplicate source key')
@app.get('/',response_class=HTMLResponse)
def home():return Path(__file__).with_name('index.html').read_text()
@app.get('/health')
def health():
    with db() as c:c.execute('SELECT 1')
    return {'status':'ok'}
@app.post('/api/users')
def user_create(body:Credential,u=Depends(actor)):
    require(u,'admin');token=secrets.token_urlsafe(40);ident=str(uuid.uuid4())
    with db() as c:c.execute('INSERT INTO users(id,name,role,token) VALUES (?,?,?,?)',(ident,body.name,body.role,digest(token)));audit(c,u,'user:create',ident)
    return {'id':ident,'token':token}
@app.delete('/api/users/{ident}')
def revoke(ident:str,u=Depends(actor)):
    require(u,'admin')
    if ident=='bootstrap' or ident==u['id']:raise HTTPException(409,'Cannot revoke bootstrap or self')
    with db() as c:
        if not c.execute('UPDATE users SET revoked=1 WHERE id=?',(ident,)).rowcount:raise HTTPException(404,'Unknown user')
        audit(c,u,'user:revoke',ident)
    return {'revoked':True}
@app.post('/api/ledger')
def ledger(b:Ledger,u=Depends(actor)):
    require(u,'admin','analyst');d=b.model_dump()
    with db() as c:unique(get(c,'ledger'),['period','account','kind'],d);return {'id':add(c,'ledger',d,u)}
@app.post('/api/invoices')
def invoice(b:Invoice,u=Depends(actor)):
    require(u,'admin','analyst');d=b.model_dump(mode='json')
    if b.paid>b.amount or b.amount==0:raise HTTPException(422,'Invalid invoice amounts')
    with db() as c:unique(get(c,'invoice'),['reference','party','direction'],d);return {'id':add(c,'invoice',d,u,'pending')}
@app.post('/api/transactions')
def transaction(b:Transaction,u=Depends(actor)):
    require(u,'admin','analyst');d=b.model_dump()
    with db() as c:unique(get(c,'transaction'),['reference','side'],d);return {'id':add(c,'transaction',d,u)}
@app.post('/api/close')
def close(b:CloseTask,u=Depends(actor)):
    require(u,'admin','analyst')
    with db() as c:unique(get(c,'close'),['name','period'],b.model_dump(mode='json'));return {'id':add(c,'close',b.model_dump(mode='json'),u,'pending')}
@app.post('/api/adoption')
def adoption(b:Adoption,u=Depends(actor)):
    require(u,'admin','analyst')
    if b.active>b.eligible:raise HTTPException(422,'Active exceeds eligible')
    with db() as c:unique(get(c,'adoption'),['workflow','period'],b.model_dump());return {'id':add(c,'adoption',b.model_dump(),u)}
@app.post('/api/approvals/{ident}')
def approve(ident:str,b:Decision,u=Depends(actor)):
    require(u,'approver')
    with db() as c:
        r=c.execute('SELECT * FROM records WHERE id=?',(ident,)).fetchone()
        if not r:raise HTTPException(404,'Unknown record')
        if r['type'] not in ['invoice','close'] or r['status']!='pending' or r['owner']==u['id']:raise HTTPException(409,'Not eligible for independent approval')
        c.execute('UPDATE records SET status=? WHERE id=?',(b.decision,ident));add(c,'decision',{'target':ident,**b.model_dump()},u);audit(c,u,b.decision,ident)
    return {'status':b.decision}
@app.post('/api/import')
def ingest(b:Import,u=Depends(actor)):
    require(u,'admin','analyst')
    with db() as c:
        unique(get(c,'import'),['provider','source_reference'],b.model_dump());existing=get(c,'ledger');ids=[]
        for row in b.rows:
            d=row.model_dump();unique(existing,['period','account','kind'],d);existing.append(d);ids.append(add(c,'ledger',{**d,'provider':b.provider,'source_reference':b.source_reference},u))
        add(c,'import',{'provider':b.provider,'source_reference':b.source_reference,'ids':ids},u)
    return {'imported':len(ids),'ids':ids}
@app.get('/api/records/{kind}')
def records(kind:Literal['ledger','invoice','transaction','close','adoption','decision','import'],u=Depends(actor)):
    with db() as c:return get(c,kind)
@app.get('/api/dashboard')
def dashboard(as_of:date|None=None,u=Depends(actor)):
    as_of=as_of or date.today()
    with db() as c:
        rows=get(c,'ledger');inv=get(c,'invoice');tx=get(c,'transaction');cl=get(c,'close');ad=get(c,'adoption')
    rev=sum(r['actual'] for r in rows if r['kind']=='revenue');exp=sum(r['actual'] for r in rows if r['kind']=='expense');cost=sum(r['cost'] for r in ad);benefit=sum(r['verified_benefit'] for r in ad);eligible=sum(r['eligible'] for r in ad)
    return {'as_of':str(as_of),'revenue':rev,'expense':exp,'operating_surplus':rev-exp,'variance':report(rows),'forecast':forecast(rows),'payables':aging([r for r in inv if r['direction']=='AP'],as_of),'receivables':aging([r for r in inv if r['direction']=='AR'],as_of),'reconciliation':reconcile([r for r in tx if r['side']=='ledger'],[r for r in tx if r['side']=='bank']),'close':cl,'quality':quality(rows),'adoption_pct':100*sum(r['active'] for r in ad)/eligible if eligible else None,'investment':cost,'verified_benefit':benefit,'roi_pct':100*(benefit-cost)/cost if cost else None,'sources':[r['id'] for r in rows],'adoption_sources':[r['id'] for r in ad]}
@app.post('/api/scenario')
def scenario(b:Scenario,u=Depends(actor)):
    d=dashboard(u=u);return {'baseline_revenue':d['revenue'],'baseline_expense':d['expense'],'scenario_revenue':int((Decimal(d['revenue'])*(1+Decimal(str(b.revenue_change_pct))/100)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)),'scenario_expense':int((Decimal(d['expense'])*(1+Decimal(str(b.expense_change_pct))/100)).quantize(Decimal('1'),rounding=ROUND_HALF_UP)),'sources':d['sources']}
@app.get('/api/briefing')
def briefing(u=Depends(actor)):
    d=dashboard(u=u);return {'method':'deterministic evidence-grounded report; no external LLM','findings':[{'text':f"Operating surplus: {d['operating_surplus']/100:,.2f} USD",'sources':d['sources']},{'text':f"Reconciliation exceptions: {sum(r['status']=='exception' for r in d['reconciliation'])}",'sources':[v['id'] for r in d['reconciliation'] for v in [r['left'],r['right']] if v]},{'text':f"ROI: {d['roi_pct'] if d['roi_pct'] is not None else 'not available'}",'sources':d['adoption_sources']}],'review_required':True}
@app.get('/api/audit')
def audit_log(u=Depends(actor)):
    require(u,'admin','approver')
    with db() as c:return [dict(r) for r in c.execute('SELECT * FROM audit ORDER BY seq')]
@app.post('/api/demo')
def demo(u=Depends(actor)):
    require(u,'admin')
    if os.getenv('FINANCEIQ_DEMO','false').lower()!='true':raise HTTPException(403,'Demo disabled')
    with db() as c:
        if c.execute('SELECT 1 FROM records LIMIT 1').fetchone():raise HTTPException(409,'Demo requires empty database')
        for i in range(1,7):
            for account,kind,budget,actual in [('Services','revenue',100000000,95000000+i*2000000),('Payroll','expense',60000000,57000000+i*1000000),('Cloud','expense',10000000,9000000+i*300000)]:add(c,'ledger',{'period':f'2026-{i:02}','account':account,'kind':kind,'budget':budget,'actual':actual},u)
        for direction,amount in [('AP',450000),('AR',890000)]:add(c,'invoice',{'reference':direction+'-001','party':'Synthetic partner','direction':direction,'amount':amount,'paid':0,'due':'2026-12-01'},u,'pending')
        for side,amount in [('ledger',100000),('bank',99000)]:add(c,'transaction',{'reference':'TX-001','side':side,'amount':amount},u)
        add(c,'close',{'name':'Review reconciliation','period':'2026-12','due':'2027-01-05'},u,'pending');add(c,'adoption',{'period':'2026-12','workflow':'Reporting automation','eligible':40,'active':28,'cost':500000,'verified_benefit':800000},u)
    return {'synthetic':True}

@app.post('/api/briefing/ai')
def ai_briefing(u=Depends(actor)):
    """Optional local OpenAI-compatible inference; never executes tools or changes records."""
    require(u,'admin','analyst')
    if os.getenv('FINANCEIQ_ENABLE_AI','false').lower()!='true':raise HTTPException(403,'AI inference disabled')
    import urllib.request, urllib.error
    from urllib.parse import urlsplit
    endpoint=os.getenv('FINANCEIQ_AI_URL','http://127.0.0.1:11434/v1/chat/completions');parsed=urlsplit(endpoint)
    if parsed.scheme!='http' or parsed.hostname not in ('127.0.0.1','localhost') or parsed.username or parsed.password:raise HTTPException(503,'Only loopback inference endpoint permitted')
    evidence=briefing(u=u)['findings'];payload={'model':os.getenv('FINANCEIQ_AI_MODEL','local-model'),'messages':[{'role':'system','content':'Write a concise draft finance briefing using only the supplied findings. Do not invent figures or recommend executing transactions. Identify uncertainty. Human review required.'},{'role':'user','content':json.dumps(evidence)}],'temperature':0,'max_tokens':500}
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):return None
    try:
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect());request=urllib.request.Request(endpoint,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
        with opener.open(request,timeout=20) as resp:result=json.loads(resp.read(1000000))
        draft=result['choices'][0]['message']['content']
        if not isinstance(draft,str) or not draft.strip():raise ValueError('Empty draft')
    except (OSError,ValueError,KeyError,IndexError,TypeError):raise HTTPException(502,'Local model unavailable or invalid response')
    return {'draft':draft[:8000],'evidence':evidence,'review_required':True,'verified':False,'method':'optional local LLM draft; not automatically verified'}
