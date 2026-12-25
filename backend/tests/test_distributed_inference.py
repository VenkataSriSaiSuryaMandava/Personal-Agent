import json
import ssl
import subprocess
import threading
import time
import urllib.error
import urllib.request
from unittest.mock import MagicMock, Mock, patch

import pytest

from aegis.distributed import inference_rpc as rpc
from aegis.distributed.inference_server import TLSServer, handler
from aegis.models.gemini import GeminiProvider
from aegis.models.registry import GEMINI_MODEL
from aegis.security.gateway import GatewayDenied, ProviderUnavailable
from aegis.security.prompts import PromptId, TRUSTED_PROMPTS

KEY = b'a'*32


@pytest.fixture
def service(tmp_path, monkeypatch, request):
    from aegis.distributed import dispatch
    import tempfile
    from pathlib import Path
    directory = tempfile.TemporaryDirectory(dir='/tmp')
    monkeypatch.setattr(dispatch, 'DIRECTORY', Path(directory.name))
    cert, key, shared = (tmp_path / name for name in ('cert.pem','tls.key','rpc.key'))
    config = tmp_path/'openssl.cnf'
    config.write_text('[req]\ndistinguished_name=dn\nprompt=no\nx509_extensions=ext\n[dn]\nCN=localhost\n[ext]\nsubjectAltName=DNS:localhost\n')
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
                    '-config',str(config),'-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
    shared.write_text(KEY.hex())
    monkeypatch.setenv('AEGIS_INFERENCE_RPC_CA_FILE',str(cert))
    monkeypatch.setenv('AEGIS_INFERENCE_RPC_KEY_FILE',str(shared))
    provider = GeminiProvider('synthetic-api-key',GEMINI_MODEL)
    provider._opener = MagicMock()
    response = provider._opener.open.return_value.__enter__.return_value
    response.read.return_value = json.dumps({'candidates':[{'content':{'parts':[{'text':'verified fixture'}]}}]}).encode()
    enabled = Mock()
    guard = rpc.ReplayGuard(KEY,tmp_path/'replay.sqlite')
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.load_cert_chain(cert,key)
    factory = lambda **kw: provider
    if getattr(request, "param", None) == "vault":
        from aegis.distributed import inference_server, provider_vault
        from aegis.models import openai_compatible
        from aegis.policy import DataClass

        vault = provider_vault.ProviderVault(tmp_path / "vault.sqlite", b"v" * 32)
        record = vault.execute(
            provider_vault.VaultRequest(action="list"), "synthetic-vault-key"
        )["connections"][0]
        vault.execute(provider_vault.VaultRequest(
            action="configure", provider="gemini", revision=record["revision"],
            model=GEMINI_MODEL, enabled=True,
        ))
        route = openai_compatible.ReviewedRoute(
            "gemini", GEMINI_MODEL, "gemini", "fixture-account",
            frozenset({DataClass.PUBLIC}), per_minute=2, credential_revision=record["revision"],
        )
        monkeypatch.setattr(openai_compatible, "APPROVED_ROUTES", (route,))
        monkeypatch.setattr(provider_vault, "configured_vault", lambda: vault)

        def vault_factory(*, api_key, model):
            assert api_key == "synthetic-vault-key"
            assert model == GEMINI_MODEL
            return provider

        monkeypatch.setattr(inference_server, "GeminiProvider", vault_factory)
        factory = None

    elif getattr(request, "param", None) in {"groq", "openrouter", "omniroute", "freellmapi"}:
        from aegis.distributed import dynamic_inference, provider_vault
        from aegis.models import openai_compatible
        from aegis.policy import DataClass

        identifier = request.param
        model = "fixture/model:free"
        vault = provider_vault.ProviderVault(tmp_path / "vault.sqlite", b"v" * 32)
        record = next(row for row in vault.execute(provider_vault.VaultRequest(action="list"))["connections"]
                      if row["provider"] == identifier)
        vault.execute(provider_vault.VaultRequest(
            action="replace", provider=identifier, revision=record["revision"],
            credential="synthetic-wire-key",
        ))
        record = next(row for row in vault.execute(provider_vault.VaultRequest(action="list"))["connections"]
                      if row["provider"] == identifier)
        vault.execute(provider_vault.VaultRequest(
            action="configure", provider=identifier, revision=record["revision"],
            model=model, enabled=True,
        ))
        route = openai_compatible.ReviewedRoute(
            identifier, model, "fixture-upstream", "fixture-account",
            frozenset({DataClass.SYNTHETIC}), credential_revision=record["revision"],
        )
        monkeypatch.setattr(openai_compatible, "APPROVED_ROUTES", (route,))
        monkeypatch.setattr(provider_vault, "configured_vault", lambda: vault)
        adapter = openai_compatible.OpenAICompatibleProvider
        wire = MagicMock()
        wire.return_value.__enter__.return_value.read.return_value = json.dumps({
            "model": model, "choices": [{"finish_reason": "stop", "message": {"content": "verified fixture"}}],
            "usage": {"total_tokens": 3},
        }).encode()
        monkeypatch.setattr(openai_compatible, "OpenAICompatibleProvider",
                            lambda route, key: adapter(route, key, open_request=wire))
        provider = wire
        factory = None

    with TLSServer(('127.0.0.1',0),handler(guard,enabled,factory),tls) as server:
        monkeypatch.setattr(rpc,'URL',f'https://localhost:{server.server_port}'+rpc.PATH)
        if isinstance(provider, MagicMock):
            monkeypatch.setattr(dynamic_inference, "DYNAMIC_URL", rpc.URL + "/reviewed")

        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield provider, enabled, guard, cert
        finally:
            server.shutdown()
            thread.join(timeout=5)
            directory.cleanup()


def send(envelope, cert):
    request=urllib.request.Request(rpc.URL,data=rpc.canonical(envelope),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request,context=ssl.create_default_context(cafile=str(cert)),timeout=4) as response:
        return json.load(response)


def test_real_provider_request_over_tls(service):
    provider, enabled, _, _ = service
    assert rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL,recheck=lambda: None)=='verified fixture'
    request=provider._opener.open.call_args.args[0]
    assert request.full_url.startswith('https://generativelanguage.googleapis.com/')
    assert json.loads(request.data)['contents'][0]['parts'][0]['text']==TRUSTED_PROMPTS[PromptId.GENERAL_KNOWLEDGE].text
    assert enabled.call_count>=3


@pytest.mark.parametrize("service", ["vault"], indirect=True)
def test_vault_dispatch_binds_classification_revision_and_durable_quota(service):
    from aegis.distributed import provider_vault
    from aegis.security.rate_limit import RateLimitExceeded

    provider, _, guard, _ = service
    with pytest.raises(GatewayDenied):
        rpc.remote_inference(PromptId.JOB_SEARCH_DEMO, GEMINI_MODEL, recheck=lambda: None)
    assert not provider._opener.open.called
    assert rpc.remote_inference(
        PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL, recheck=lambda: None,
    ) == "verified fixture"
    provider._opener.reset_mock()

    vault = provider_vault.configured_vault()

    def replace_before_dispatch():
        record = vault.execute(provider_vault.VaultRequest(action="list"))["connections"][0]
        vault.execute(provider_vault.VaultRequest(
            action="replace", provider="gemini", revision=record["revision"],
            credential="synthetic-replacement",
        ))

    with pytest.raises(GatewayDenied):
        rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL, recheck=replace_before_dispatch)
    assert not provider._opener.open.called

    reopened = rpc.ReplayGuard(guard.key, guard.path)
    with pytest.raises(RateLimitExceeded):
        reopened.reserve({"nonce": "sibling-route", "model": "other-model"},
                         quota_group="fixture-account", per_minute=2)
    reopened.reserve({"nonce": "independent-route", "model": "other-model"},
                     quota_group="other-account", per_minute=2)


@pytest.mark.parametrize("service", ["groq", "openrouter", "omniroute", "freellmapi"], indirect=True)
def test_alternate_signed_dispatch_and_shared_backoff(service):
    from aegis.distributed.dynamic_inference import remote_reviewed
    from aegis.distributed.usage_report import summarize
    from aegis.models.openai_compatible import APPROVED_ROUTES, ENDPOINTS
    from aegis.security.rate_limit import RateLimitExceeded

    wire, _, guard, _ = service
    route, = APPROVED_ROUTES
    args = ("reviewed_conversation", "synthetic", route.model, "Synthetic fixture")
    result = remote_reviewed(*args, provider=route.provider, recheck=lambda: None)
    assert result.text == "verified fixture"
    assert wire.call_args.args[0].full_url == ENDPOINTS[route.provider]

    report = summarize(guard.path)
    assert report["providers"][route.provider]["outcomes"]["completed"] == 1
    assert report["upstreams"]["fixture-upstream"]["reported_tokens"]["total_tokens"]["known_total"] == 3

    wire.side_effect = urllib.error.HTTPError("https://fixture.invalid", 429, "Fixture quota", {}, None)
    with pytest.raises(RateLimitExceeded):
        remote_reviewed(*args, provider=route.provider, recheck=lambda: None)
    reopened = rpc.ReplayGuard(guard.key, guard.path)
    with pytest.raises(RateLimitExceeded, match="cooling down"):
        reopened.reserve({"nonce": "sibling", "model": "fixture"}, quota_group=route.quota_group)
    assert summarize(guard.path)["outcomes"]["quota_declined"] == 1
    assert wire.call_count == 2


def test_replay_rejected_over_tls(service):
    provider, _, _, cert=service
    envelope=rpc.issue(KEY,PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL)
    with rpc.pending(KEY, envelope, lambda: None):
        assert send(envelope,cert)['message']=='verified fixture'
    with pytest.raises(urllib.error.HTTPError) as err:
        send(envelope,cert)
    assert err.value.code==403
    err.value.close()
    assert provider._opener.open.call_count==1


@pytest.mark.parametrize('kind',['tamper','wrong_key','expired','private','wrong_audience','extra'])
def test_denial_no_provider_call(service,kind):
    provider, _, _, cert=service
    envelope=rpc.issue(b'b'*32 if kind=='wrong_key' else KEY,PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL,now=int(time.time())-31 if kind=='expired' else None)
    if kind=='tamper': envelope['claims']['prompt_id']='job_search_demo'
    if kind=='private': envelope['claims']['prompt_id']='private_resume'
    if kind=='wrong_audience': envelope['claims']['audience']='career'
    if kind=='extra': envelope['claims']['prompt']='private resume'
    if kind in {'private','wrong_audience','extra'}:
        import hmac, hashlib
        envelope['signature']=hmac.new(KEY,rpc.canonical(envelope['claims']),hashlib.sha256).hexdigest()
    with pytest.raises(urllib.error.HTTPError) as err:
        send(envelope,cert)
    assert err.value.code==403
    err.value.close()
    provider._opener.open.assert_not_called()


def test_service_stop(service):
    provider, enabled, _, _=service
    enabled.side_effect=GatewayDenied('stopped')
    with pytest.raises(GatewayDenied): rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL,recheck=lambda: None)
    provider._opener.open.assert_not_called()


def test_wrong_hostname(service,monkeypatch):
    provider, _, _, _=service
    monkeypatch.setattr(rpc,'URL',rpc.URL.replace('localhost','127.0.0.1'))
    with pytest.raises(ProviderUnavailable): rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL,recheck=lambda: None)
    provider._opener.open.assert_not_called()


def test_replay_persists(tmp_path):
    path=tmp_path/'replay.sqlite'
    envelope=rpc.issue(KEY,PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL)
    rpc.ReplayGuard(KEY,path).verify(envelope)
    with pytest.raises(GatewayDenied): rpc.ReplayGuard(KEY,path).verify(envelope)


def test_backend_opt_in_uses_existing_controls(service,monkeypatch):
    from aegis.services import inference
    from aegis.schemas.inference import InferenceRequest
    monkeypatch.setenv('AEGIS_DISTRIBUTED_INFERENCE','1')
    monkeypatch.setenv('AEGIS_CLOUD_ENABLED','1')
    with patch.object(inference.runtime_controls,'require_cloud') as control, patch.object(inference.limiter,'acquire') as quota, patch.object(inference,'create_provider') as local:
        result=inference.run_inference(InferenceRequest(prompt_id=PromptId.GENERAL_KNOWLEDGE,approved=True), reauthorize=lambda: None)
        assert result.message=='verified fixture'
        quota.assert_called_once()
        assert control.call_count>=3
        local.assert_not_called()


def test_backend_denied_no_remote(monkeypatch):
    from aegis.services import inference
    from aegis.schemas.inference import InferenceRequest
    monkeypatch.setenv('AEGIS_DISTRIBUTED_INFERENCE','1')
    monkeypatch.setenv('AEGIS_CLOUD_ENABLED','1')
    with patch.object(inference.runtime_controls,'require_cloud',side_effect=GatewayDenied('stopped')), patch.object(rpc,'remote_inference') as remote:
        with pytest.raises(GatewayDenied): inference.run_inference(InferenceRequest(prompt_id=PromptId.GENERAL_KNOWLEDGE,approved=True), reauthorize=lambda: None)
        remote.assert_not_called()


def test_service_hard_quota(service):
    from aegis.security.rate_limit import RateLimitExceeded
    provider, _, _, _ = service
    for _ in range(3):
        assert rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL,recheck=lambda: None)=='verified fixture'
    with pytest.raises(RateLimitExceeded):
        rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE,GEMINI_MODEL,recheck=lambda: None)
    assert provider._opener.open.call_count==3


def test_existing_owner_api_routes_over_tls(service,authenticated_environment,monkeypatch):
    from aegis.security.access import limiter
    from aegis.security.runtime_controls import runtime_controls
    from aegis.storage.settings import ApplicationSettings, save_settings
    client, _, _, path, _ = authenticated_environment
    save_settings(ApplicationSettings(cloud_enabled=True),1,path)
    monkeypatch.setattr(runtime_controls,'path',path)
    monkeypatch.setattr(limiter,'path',path)
    monkeypatch.setenv('AEGIS_CLOUD_ENABLED','1')
    monkeypatch.setenv('AEGIS_DISTRIBUTED_INFERENCE','1')
    provider, _, _, _ = service
    body={'prompt_id':'general_knowledge','approved':True}
    result=client.post('/api/v1/inference',json=body)
    assert result.status_code==200, result.text
    assert result.json()['message']=='verified fixture'
    assert client.post('/api/v1/inference',json=body,headers={'Authorization':'Bearer invalid'}).status_code==401
    assert client.post('/api/v1/inference',json={**body,'prompt':'private'}).status_code==422
    monkeypatch.setenv('AEGIS_RUNTIME_MODE','public')
    assert client.post('/api/v1/inference',json=body).status_code==403
    assert provider._opener.open.call_count==1


def test_remote_failure_does_not_fall_back(monkeypatch):
    from aegis.services import inference
    from aegis.schemas.inference import InferenceRequest
    monkeypatch.setenv('AEGIS_DISTRIBUTED_INFERENCE','1')
    monkeypatch.setenv('AEGIS_CLOUD_ENABLED','1')
    with patch.object(inference.runtime_controls,'require_cloud'), patch.object(inference.limiter,'acquire'), patch.object(rpc,'remote_inference',side_effect=ProviderUnavailable('unavailable')), patch.object(inference,'create_provider') as local:
        with pytest.raises(ProviderUnavailable):
            inference.run_inference(InferenceRequest(prompt_id=PromptId.GENERAL_KNOWLEDGE,approved=True), reauthorize=lambda: None)
        local.assert_not_called()


def test_missing_grant_and_revoked_session(service):
    provider, _, _, cert = service
    with pytest.raises(urllib.error.HTTPError) as error:
        send(rpc.issue(KEY, PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL), cert)
    assert error.value.code == 403
    error.value.close()
    with pytest.raises(GatewayDenied):
        rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL,
                             recheck=Mock(side_effect=GatewayDenied('revoked')))
    provider._opener.open.assert_not_called()


def test_stopped_between_reservation_and_dispatch(service, authenticated_environment, monkeypatch):
    from aegis.security.access import limiter
    from aegis.security.runtime_controls import runtime_controls
    from aegis.storage.settings import ApplicationSettings, save_settings
    client, _, _, path, _ = authenticated_environment
    save_settings(ApplicationSettings(cloud_enabled=True), 1, path)
    monkeypatch.setattr(runtime_controls, 'path', path)
    monkeypatch.setattr(limiter, 'path', path)
    monkeypatch.setenv('AEGIS_CLOUD_ENABLED', '1')
    monkeypatch.setenv('AEGIS_DISTRIBUTED_INFERENCE', '1')
    provider, _, guard, _ = service
    reserve = guard.reserve

    def stop(claims):
        reserve(claims)
        save_settings(ApplicationSettings(emergency_stop=True), 2, path)

    monkeypatch.setattr(guard, 'reserve', stop)
    result = client.post('/api/v1/inference', json={'prompt_id':'general_knowledge','approved':True})
    assert result.status_code == 403
    provider._opener.open.assert_not_called()


def test_usage_ledger(service):
    provider, _, guard, _ = service
    response = provider._opener.open.return_value.__enter__.return_value
    response.read.return_value = json.dumps({
        'candidates':[{'content':{'parts':[{'text':'ok'}]}}],
        'usageMetadata':{'promptTokenCount':17,'candidatesTokenCount':4,'totalTokenCount':21}
    }).encode()
    rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL, recheck=lambda: None)
    with rpc.closing(rpc.sqlite3.connect(guard.path)) as db:
        assert db.execute('SELECT status,input_tokens,output_tokens,total_tokens FROM dispatch_usage').fetchall() == [('completed',17,4,21)]


def test_true_must_be_boolean():
    from aegis.schemas.inference import InferenceRequest
    with pytest.raises(ValueError):
        InferenceRequest(prompt_id="general_knowledge", approved=1)


def test_restart_keeps_unknown_usage_and_replay(tmp_path):
    path = tmp_path / "ledger.sqlite"
    guard = rpc.ReplayGuard(KEY, path)
    envelope = rpc.issue(KEY, PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL)
    guard.verify(envelope)
    guard.reserve(envelope["claims"])
    restarted = rpc.ReplayGuard(KEY, path)
    restarted.recover_interrupted()
    restarted.recover_interrupted()
    with pytest.raises(GatewayDenied):
        restarted.verify(envelope)
    with rpc.closing(rpc.sqlite3.connect(path)) as db:
        assert db.execute("SELECT status,total_tokens FROM dispatch_usage").fetchall() == [("uncertain", None)]
        assert db.execute("SELECT count(*) FROM api_usage").fetchone() == (1,)


def test_unusable_response_keeps_provider_usage(service):
    provider, _, guard, _ = service
    response = provider._opener.open.return_value.__enter__.return_value
    response.read.return_value = b'{"usageMetadata":{"totalTokenCount":19}}'
    with pytest.raises(ProviderUnavailable):
        rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL, recheck=lambda: None)
    assert provider._opener.open.call_count == 1
    with rpc.closing(rpc.sqlite3.connect(guard.path)) as db:
        assert db.execute("SELECT status,total_tokens FROM dispatch_usage").fetchall() == [("uncertain", 19)]


def test_operator_stop_during_callback(service):
    provider, enabled, _, _ = service

    def stop():
        enabled.side_effect = GatewayDenied("stopped")

    with pytest.raises(GatewayDenied):
        rpc.remote_inference(PromptId.GENERAL_KNOWLEDGE, GEMINI_MODEL, recheck=stop)
    provider._opener.open.assert_not_called()


@pytest.mark.parametrize("service", ["vault"], indirect=True)
def test_free_gemini_signed_validation_and_template(service, monkeypatch):
    import time
    from pathlib import Path
    from aegis.distributed import gemini_review as review, provider_vault, dynamic_inference
    from aegis.models import openai_compatible

    provider, _, guard, _ = service
    vault = provider_vault.configured_vault()
    monkeypatch.setattr(openai_compatible, "APPROVED_ROUTES", ())
    def connection():
        return vault.execute(provider_vault.VaultRequest(action="list"))["connections"][0]

    def begin():
        return vault.execute(provider_vault.VaultRequest(
            action="validate", provider="gemini", revision=connection()["revision"]))

    monkeypatch.setattr(dynamic_inference, "DYNAMIC_URL", rpc.URL + "/reviewed")
    def send_checked(purpose, prompt):
        return dynamic_inference.remote_reviewed(
            purpose, "synthetic", GEMINI_MODEL, prompt, recheck=lambda: None)

    assert not begin()["reviewed"]
    revision = connection()["revision"]
    evidence = Path(vault.path).with_name("gemini-review.json")
    evidence.touch(mode=0o600)
    metadata = dict(reviewed=int(time.time()), revision=revision, model=GEMINI_MODEL,
                    billing="unlinked", tier="free", scope=review.SCOPE, spending="0")
    for override in [{"billing":"linked"}, {"tier":"paid"}, {"model":"invalid"},
                     {"revision":"0"*32}, {"reviewed":0}, {"spending":"1"}]:
        evidence.write_text(json.dumps({**metadata,**override}))
        assert not begin()["reviewed"]
    evidence.write_text(json.dumps(metadata))
    stale = begin()
    staged = begin()
    assert staged["reviewed"]
    for purpose, text in [(review.PROBE, stale["attempt"]), (review.NOTES, "history"),
                          (review.NOTES, "unreviewed synthetic phrase")]:
        with pytest.raises(GatewayDenied):
            send_checked(purpose, text)
    assert not provider._opener.open.called
    response = provider._opener.open.return_value.__enter__.return_value
    response.read.return_value = json.dumps({"candidates":[{"content":{"parts":[{"text":"OK"}]}}]}).encode()
    assert send_checked(review.PROBE,staged["attempt"]).text == "OK"
    assert provider._opener.open.call_count == 1
    assert connection()["validated"]
    assert review.PROBE_TEXT in provider._opener.open.call_args.args[0].data.decode()
    response.read.return_value = json.dumps({"candidates":[{"content":{"parts":[{"text":"CREATED"}]}}]}).encode()
    assert send_checked(review.NOTES,"history").text == "CREATED"
    assert review.template("history") in provider._opener.open.call_args.args[0].data.decode()
    evidence.chmod(0o644)
    assert not connection()["eligible"]
    with pytest.raises(GatewayDenied):
        send_checked(review.NOTES,"agenda")
    evidence.chmod(0o600)
    vault.execute(provider_vault.VaultRequest(action="replace",provider="gemini",
        revision=revision,credential="synthetic-replacement"))
    assert not connection()["reviewed"]
    with pytest.raises(GatewayDenied):
        send_checked(review.NOTES,"task")
    assert provider._opener.open.call_count==2
