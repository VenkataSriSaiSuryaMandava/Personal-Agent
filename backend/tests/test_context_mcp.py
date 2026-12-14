import io
import json
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from aegis.distributed import context_mcp as server, context_host as host
from aegis.schemas.conversation import ConversationRequest
from aegis.security.gateway import ProviderUnavailable
from aegis.services import conversation


def payload(message='Explain sorting',history=None):
    return ConversationRequest(message=message,history=history or [],classification='public',approved=True)


def test_real_mcp_process():
    p=payload('Explain café',[{'user':'One','assistant':'Two'}])
    result=host.assemble_context(p)
    assert json.loads(result)=={'message':p.message,'history':[t.model_dump() for t in p.history]}
    assert len(result.encode())<len(json.dumps(json.loads(result),ensure_ascii=False).encode())


def test_utf8_budget():
    with pytest.raises(ValueError): server.assemble({'message':'😀'*4000,'history':[{'user':'a','assistant':'b'}]})


def test_no_unreviewed_extra_fields():
    with pytest.raises(ValueError): server.assemble({'message':'hi','history':[],'memory':'not requested'})


def test_unknown_tool_and_lifecycle():
    def m(i,method,params): return dict(jsonrpc='2.0',id=i,method=method,params=params)
    requests=[m(1,'tools/list',{}),m(2,'initialize',{'protocolVersion':server.VERSION,'capabilities':{},'clientInfo':{}}),{'jsonrpc':'2.0','method':'notifications/initialized'},m(3,'tools/list',{}),m(4,'tools/call',{'name':'memory.dump','arguments':{}})]
    data=io.BytesIO();server.serve(io.BytesIO(b''.join(json.dumps(r).encode()+b'\n' for r in requests)),data)
    r=[json.loads(x) for x in data.getvalue().splitlines()]
    assert 'error' in r[0] and r[2]['result']['tools']==[server.TOOL] and 'error' in r[3]


def test_duplicate_fields():
    out=io.BytesIO();server.serve(io.BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"ping","method":"tools/list"}\n'),out)
    assert 'error' in json.loads(out.getvalue())


def test_spawn_failure(monkeypatch):
    monkeypatch.setattr(host.subprocess,'Popen',Mock(side_effect=OSError('secret')))
    with pytest.raises(ProviderUnavailable,match='Context service unavailable') as e: host.assemble_context(payload())
    assert 'secret' not in str(e.value)


def test_bounded_worker_slots(monkeypatch):
    slot=Mock();slot.acquire.return_value=False;monkeypatch.setattr(host,'SLOTS',slot)
    with pytest.raises(ProviderUnavailable,match='busy'): host.assemble_context(payload())
    slot.release.assert_not_called()


def test_denied_content_not_sent_to_worker(monkeypatch):
    monkeypatch.setattr(conversation,'check_enabled',lambda **_:None)
    worker=Mock();monkeypatch.setattr(conversation,'assemble_context',worker)
    from aegis.security.gateway import GatewayDenied
    with pytest.raises(GatewayDenied): conversation.run_conversation(payload('Contact example@example.invalid'))
    worker.assert_not_called()


def test_escaping_at_budget():
    p=payload('a', [{'user':'b','assistant':'\x01'*15998}])
    assert json.loads(host.assemble_context(p))['history'][0]['assistant']==p.history[0].assistant


def test_memory_context_rejects_oversized_selection(monkeypatch):
    from aegis.services.agents import memory

    monkeypatch.setattr(
        memory, "selected",
        lambda *args: {"title": "x" * 4001},
    )
    worker = Mock()
    monkeypatch.setattr(memory, "invoke", worker)

    with pytest.raises(ValueError):
        memory.prepare(1, object(), None)

    worker.assert_not_called()


def test_memory_context_rejects_worker_mismatch(monkeypatch):
    from aegis.services.agents import memory

    monkeypatch.setattr(
        memory, "selected",
        lambda *args: {"title": "Synthetic memory"},
    )
    monkeypatch.setattr(
        memory, "invoke",
        lambda *args: {"transcript": "unexpected"},
    )

    with pytest.raises(RuntimeError, match="response mismatch"):
        memory.prepare(1, object(), None)


def test_memory_context_rejects_changed_record(monkeypatch):
    from aegis.services.agents import memory

    selection = Mock(side_effect=[
        {"title": "Original synthetic memory"},
        {"title": "Changed synthetic memory"},
    ])

    monkeypatch.setattr(memory, "selected", selection)
    monkeypatch.setattr(
        memory, "invoke",
        lambda skill, arguments: server.assemble(arguments),
    )

    with pytest.raises(LookupError):
        memory.prepare(1, object(), None)


def test_memory_context_returns_validated_projection(monkeypatch):
    from aegis.services.agents import memory

    monkeypatch.setattr(
        memory, "selected",
        lambda *args: {"title": "Synthetic memory"},
    )
    monkeypatch.setattr(
        memory, "invoke",
        lambda skill, arguments: server.assemble(arguments),
    )

    result = memory.prepare(1, object(), None)

    assert result["input_bytes"] > 0
    assert result["serialized_bytes"] > 0
    assert "Synthetic memory" in result["transcript"]
