from notes_migration_helpers import remove_schema_18

from concurrent.futures import ThreadPoolExecutor
import json
import pytest
from aegis.models.gemini import StructuredResponse
from aegis.schemas.career import ResumeMetadata
from aegis.schemas.discovery import JobListing, JobSourceInput
from aegis.services import candidate_ai
from aegis.storage import career, discovery
from aegis.storage.database import connect
from aegis.storage.settings import load_settings, save_settings
from aegis.storage.migrations import initialize_database
from aegis.security.rate_limit import PersistentRateLimiter

BASE = '/api/v1/career/candidate-ai'

@pytest.fixture
def env(authenticated_environment, monkeypatch):
    client, service, token, path, now = authenticated_environment
    for key, value in {'AEGIS_RUNTIME_MODE':'private','AEGIS_CLOUD_ENABLED':'1','AEGIS_AI_ENABLED':'1','AEGIS_PUBLIC_DEMO':'0','AEGIS_DEMO_MODE':'0','AEGIS_EMERGENCY_STOP':'0'}.items():
        monkeypatch.setenv(key,value)
    monkeypatch.delenv('AEGIS_CANDIDATE_GEMINI_TERMS_REVIEWED',raising=False)
    settings=load_settings(path)
    save_settings(settings.settings.model_copy(update={'cloud_enabled':True}),settings.revision,path)
    monkeypatch.setattr(career, "parse_resume", lambda data, media_type: data.decode("utf-8"))
    resume=career.create_resume(1,ResumeMetadata(title='Fixture',media_type='text/plain'),b'Python development\ncontact@example.invalid',path)
    source=discovery.create_source(1,JobSourceInput(provider='lever',board='synthetic',company='Synthetic'),path)
    discovery.cache_snapshot(1,source['id'],source['revision'],[JobListing(external_id='fixture',title='Developer',description='Python required\nSQL preferred',posting_url='https://jobs.lever.co/synthetic/fixture')],path)
    job=discovery.list_jobs(1,path)['jobs'][0]
    seen=[]
    class Provider:
        def complete_structured(self,prompt,schema,instructions):
            seen.append(json.loads(prompt))
            return StructuredResponse(json.dumps({'items':[{'requirement':'Python required','evidence':'Python development','status':'matched'}]}),{'input_tokens':42,'output_tokens':13,'total_tokens':55})
    monkeypatch.setattr(candidate_ai,'create_provider',lambda **kw:Provider())
    return client,service,token,path,now,resume,job,seen

def preview(env):
    r=env[0].post(BASE+'/preview',json={'resume_id':env[5]['id'],'job_id':env[6]['id']})
    assert r.status_code==200,r.text
    return r.json()

def execute(env,p,**kw):
    return env[0].post(BASE+'/execute',json={'challenge':p['challenge'],'digest':p['digest'],'approved':True,**kw})

def enable(monkeypatch):
    monkeypatch.setenv('AEGIS_CANDIDATE_GEMINI_TERMS_REVIEWED','1')

def test_exact_consent_and_usage(env,monkeypatch):
    p=preview(env)
    assert p['transmission_enabled'] is False
    assert execute(env,p).status_code==403
    enable(monkeypatch)
    assert execute(env,p,approved=False).status_code==403
    result=execute(env,p)
    assert result.status_code==200,result.text
    assert result.json()['usage']['total_tokens']==55
    assert env[-1]==[json.loads(p['prompt'])]
    assert set(env[-1][0])=={'resume','job_description'}
    assert execute(env,p).status_code==403
    with connect(env[3]) as c:
        row=c.execute('SELECT * FROM candidate_ai_grants').fetchone()
        assert row['status']=='completed' and row['total_tokens']==55
        assert row['token_hash']!=p['challenge']
        assert c.execute('SELECT count(*) FROM api_usage').fetchone()[0]==1

@pytest.mark.parametrize('change',['resume','job','expiry','stop','guest','digest','extra','quota'])
def test_denials(env,monkeypatch,change):
    p=preview(env);enable(monkeypatch)
    kw={}
    expected=403
    if change=='resume':
        with connect(env[3]) as c:c.execute('UPDATE resume_versions SET revision=revision+1 WHERE id=?',(env[5]['id'],))
    elif change=='job':
        with connect(env[3]) as c:c.execute("UPDATE job_listings SET description='Different job' WHERE id=?",(env[6]['id'],))
    elif change=='expiry':env[4][0]+=121
    elif change=='stop':monkeypatch.setenv('AEGIS_EMERGENCY_STOP','1')
    elif change=='guest':
        monkeypatch.setenv('AEGIS_RUNTIME_MODE','public');expected=401
    elif change=='digest':kw['digest']='0'*64
    elif change=='extra':kw['prompt']='unrelated';expected=422
    elif change=='quota':
        monkeypatch.setenv('AEGIS_UNLIMITED_AI','1')
        for _ in range(3):PersistentRateLimiter(env[3],clock=lambda:env[4][0]).acquire(enforce=True)
        expected=429
    assert execute(env,p,**kw).status_code==expected
    assert not env[-1]

def test_other_session_and_revoked(env,monkeypatch):
    p=preview(env);enable(monkeypatch)
    token=env[1].sessions.create_session(1)
    r=env[0].post(BASE+'/execute',headers={'Authorization':'Bearer '+token},json={'challenge':p['challenge'],'digest':p['digest'],'approved':True})
    assert r.status_code==403
    env[1].logout(env[2])
    assert execute(env,p).status_code==401 and not env[-1]

def test_secret_rejected(env):
    with connect(env[3]) as c:c.execute("UPDATE resume_versions SET extracted_text='api_key: synthetic-secret' WHERE id=?",(env[5]['id'],))
    r=env[0].post(BASE+'/preview',json={'resume_id':env[5]['id'],'job_id':env[6]['id']})
    assert r.status_code==403 and 'synthetic-secret' not in r.text

def test_concurrent_claim(env,monkeypatch):
    p=preview(env);enable(monkeypatch)
    def go(_):
        try:
            candidate_ai.claim(env[3],1,env[2],p['challenge'],p['digest'],approved=True,clock=lambda:env[4][0]);return True
        except candidate_ai.CandidateDenied:return False
    with ThreadPoolExecutor(max_workers=5) as pool:assert sum(pool.map(go,range(5)))==1

def test_invalid_provider_output_is_consumed(env,monkeypatch):
    p=preview(env);enable(monkeypatch)
    class Bad:
        def complete_structured(self,*a):return StructuredResponse('{"items":[{"requirement":"invented","evidence":"made up","status":"matched"}]}',{})
    monkeypatch.setattr(candidate_ai,'create_provider',lambda **kw:Bad())
    assert execute(env,p).status_code==502
    assert execute(env,p).status_code==403

def test_schema_upgrade_preserves_rows(env):
    path=env[3]
    with connect(path) as c:
        remove_schema_18(c)
        original={table:[tuple(row) for row in c.execute('SELECT * FROM '+table)] for table in ('users','resume_versions','job_listings','application_settings')}
        c.execute("DROP TABLE scheduled_execution_grants")
        c.execute('DROP TABLE candidate_ai_grants');c.execute('PRAGMA user_version=14')
    initialize_database(path);initialize_database(path)
    with connect(path) as c:
        assert c.execute('PRAGMA user_version').fetchone()[0]==18
        assert c.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not c.execute('PRAGMA foreign_key_check').fetchall()
        assert all([tuple(row) for row in c.execute('SELECT * FROM '+table)]==rows for table,rows in original.items())


def test_no_retry_on_provider_failure(env,monkeypatch):
    import urllib.error
    p=preview(env);enable(monkeypatch)
    calls=[]
    class Unavailable:
        def complete_structured(self,*args):
            calls.append(1)
            raise urllib.error.HTTPError('https://example.invalid',503,'synthetic',{},None)
    monkeypatch.setattr(candidate_ai,'create_provider',lambda **kw:Unavailable())
    assert execute(env,p).status_code==503
    assert execute(env,p).status_code==403
    assert calls==[1]
    with connect(env[3]) as c:
        assert c.execute('SELECT status FROM candidate_ai_grants').fetchone()[0]=='failed'


def test_real_provider_wire_with_fake_transport(env,monkeypatch):
    from aegis.models.gemini import GeminiProvider
    p=preview(env);enable(monkeypatch)
    captured=[]
    class Body:
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def read(self,limit):
            return json.dumps({'candidates':[{'finishReason':'STOP','content':{'parts':[{'text':json.dumps({'items':[{'requirement':'Python required','evidence':'Python development','status':'matched'}]})}]}}], 'usageMetadata':{'promptTokenCount':30,'candidatesTokenCount':10,'totalTokenCount':40}}).encode()
    class Opener:
        def open(self,request,timeout):
            captured.append((request.full_url,json.loads(request.data),timeout));return Body()
    def factory(**kw):
        provider=GeminiProvider('synthetic-fixture-key',kw['requested_model']);provider._opener=Opener();return provider
    monkeypatch.setattr(candidate_ai,'create_provider',factory)
    r=execute(env,p)
    assert r.status_code==200,r.text
    assert r.json()['usage']['total_tokens']==40
    assert len(captured)==1
    url,body,timeout=captured[0]
    assert url.startswith('https://generativelanguage.googleapis.com/') and timeout==30
    assert body['contents']==[{'role':'user','parts':[{'text':p['prompt']}]}]
    assert body['systemInstruction']=={'parts':[{'text':p['instructions']}]}
    assert body['generationConfig']['responseSchema']==p['response_schema']


def test_terms_revoked_at_transport(env, monkeypatch):
    from unittest.mock import Mock
    from aegis.models.gemini import GeminiProvider

    enable(monkeypatch)
    provider = GeminiProvider("synthetic", "gemini-test")
    provider._opener = Mock()
    original = provider.complete_structured

    def prepare(*args):
        monkeypatch.delenv("AEGIS_CANDIDATE_GEMINI_TERMS_REVIEWED")
        return original(*args)

    provider.complete_structured = prepare
    monkeypatch.setattr(candidate_ai, "create_provider", lambda **kwargs: provider)
    consent = preview(env)
    assert execute(env, consent).status_code == 403
    provider._opener.open.assert_not_called()
    enable(monkeypatch)
    assert execute(env, consent).status_code == 403
