import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.engine import money,forecast
@pytest.fixture
def c(tmp_path,monkeypatch):
    monkeypatch.setenv('FINANCEIQ_DB',str(tmp_path/'test.db'));monkeypatch.setenv('FINANCEIQ_BOOTSTRAP_TOKEN','a'*40);monkeypatch.setenv('FINANCEIQ_DEMO','true')
    return TestClient(app,headers={'Authorization':'Bearer '+'a'*40})
def create(c,role):
    return {'Authorization':'Bearer '+c.post('/api/users',json={'name':role,'role':role}).json()['token']}
def test_auth(c): assert c.get('/api/dashboard',headers={'Authorization':'Bearer nope'}).status_code==401
def test_health(c): assert c.get('/health').json()=={'status':'ok'}
def test_demo(c):
    assert c.post('/api/demo').status_code==200;assert c.post('/api/demo').status_code==409
    d=c.get('/api/dashboard').json();assert d['roi_pct']==60;assert d['adoption_pct']==70;assert len(d['variance'])==18;assert d['reconciliation'][0]['status']=='exception'
def test_viewer(c):assert c.post('/api/demo',headers=create(c,'viewer')).status_code==403
def test_approval(c):
    c.post('/api/demo');r=c.get('/api/records/invoice').json()[0];path='/api/approvals/'+r['id'];body={'decision':'approved','reason':'verified'}
    assert c.post(path,json=body).status_code==403
    h=create(c,'approver');assert c.post(path,json=body,headers=h).status_code==200;assert c.post(path,json=body,headers=h).status_code==409
def test_invoice(c):assert c.post('/api/invoices',json={'reference':'a','party':'b','direction':'AP','amount':100,'paid':101,'due':'2027-01-01'}).status_code==422
def test_import(c):
    row={'period':'2027-01','account':'x','kind':'revenue','budget':100,'actual':90};b={'provider':'pigment','source_reference':'a','rows':[row,row]}
    assert c.post('/api/import',json=b).status_code==409;assert c.get('/api/records/ledger').json()==[]
    b['rows']=[row];assert c.post('/api/import',json=b).status_code==200;assert c.post('/api/import',json=b).status_code==409
@pytest.mark.parametrize('provider',['pigment','omni'])
def test_provider(c,provider):assert c.post('/api/import',json={'provider':provider,'source_reference':'x','rows':[{'period':'2027-01','account':'x','kind':'expense','budget':100,'actual':90}]}).status_code==200
def test_scenario(c):
    c.post('/api/demo');d=c.post('/api/scenario',json={'revenue_change_pct':0,'expense_change_pct':0}).json();assert d['baseline_revenue']==d['scenario_revenue']
def test_brief(c):
    c.post('/api/demo');assert c.get('/api/briefing').json()['findings'][0]['sources']
def test_audit(c):
    c.post('/api/demo');a=c.get('/api/audit').json();assert a[1]['prev']==a[0]['hash']
def test_forecast_empty():assert forecast([])['revenue'] is None
def test_money():assert money('1.005')==101
def test_adoption(c):assert c.post('/api/adoption',json={'period':'2027-01','workflow':'x','eligible':1,'active':2,'cost':0,'verified_benefit':0}).status_code==422
def test_revoke(c):
    r=c.post('/api/users',json={'name':'x','role':'viewer'}).json();assert c.delete('/api/users/'+r['id']).status_code==200;assert c.get('/api/dashboard',headers={'Authorization':'Bearer '+r['token']}).status_code==401
def test_ai_disabled(c):assert c.post('/api/briefing/ai').status_code==403

def test_ai_reject_remote(c,monkeypatch):
    monkeypatch.setenv('FINANCEIQ_ENABLE_AI','true');monkeypatch.setenv('FINANCEIQ_AI_URL','https://example.com/v1/chat/completions');assert c.post('/api/briefing/ai').status_code==503
