import json

import httpx
import pytest
from gevent import sleep

import sarj.client as client_module
from sarj.client import ENDPOINT, PROTOCOL, SarjMCPClient
from sarj.inputs import READ_TOOLS, SarjError

SYNTHETIC_KEY = "synthetic-key-for-offline-test"
CALL = "11111111-1111-4111-8111-111111111111"
RESULT = {"data": {"id": CALL, "outcome": None}, "meta": {"request_id": "synthetic"}}


def rpc(ident, result, **kwargs):
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": ident, "result": result}, **kwargs)


class TrackingStream(httpx.SyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks
        self.closed = False

    def __iter__(self):
        yield from self.chunks

    def close(self):
        self.closed = True


def service(callback=None):
    seen = []

    def handle(request):
        seen.append(request)
        assert str(request.url) == ENDPOINT
        assert request.headers["Authorization"] == "Bearer " + SYNTHETIC_KEY
        if request.method == "DELETE":
            assert request.headers["Mcp-Session-Id"] == "synthetic-session"
            return httpx.Response(204)
        body = json.loads(request.content)
        if body["method"] == "initialize":
            return rpc(
                1,
                {"protocolVersion": PROTOCOL},
                headers={
                    "Mcp-Session-Id": "synthetic-session",
                },
            )
        assert request.headers["MCP-Protocol-Version"] == PROTOCOL
        assert request.headers["Mcp-Session-Id"] == "synthetic-session"
        if body["method"] == "notifications/initialized":
            return httpx.Response(202)
        if callback:
            return callback(body)
        return rpc(2, {"structuredContent": RESULT})

    return httpx.MockTransport(handle), seen


@pytest.mark.parametrize("tool", sorted(READ_TOOLS))
def test_json_read_and_session_cleanup(tool):
    transport, seen = service()
    with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
        assert (
            client.call_read(tool, {"call_id": CALL} if tool != "listCalls" else {"limit": 1})
            == RESULT
        )
    assert client._client.is_closed
    assert seen[-1].method == "DELETE"
    assert json.loads(seen[2].content)["params"]["name"] == tool


def test_credential_check_reads_metadata_not_calls():
    transport, seen = service(
        lambda body: rpc(
            2,
            {
                "tools": [{"name": name} for name in READ_TOOLS | {"createCall"}],
            },
        )
    )
    with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
        client.check_credentials()
    assert [json.loads(r.content)["method"] for r in seen if r.method == "POST"] == [
        "initialize",
        "notifications/initialized",
        "tools/list",
    ]


def test_sse_chunks_notifications_and_unicode_close_early():
    wire = (
        ": keepalive\r\n\r\n"
        'data: {"jsonrpc":"2.0","method":"notifications/progress"}\r\n\r\n'
        'event: message\r\ndata: {"jsonrpc":"2.0","id":2,\r\n'
        'data: "result":{"structuredContent":{"data":"synthetic عربى","meta":{}}}}\r\n\r\n'
    ).encode()
    stream = TrackingStream([wire[i : i + 1] for i in range(len(wire))])
    transport, seen = service(
        lambda body: httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            stream=stream,
        )
    )
    with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
        assert client.call_read("getCall", {"call_id": CALL})["data"] == "synthetic عربى"
    assert stream.closed
    assert seen[-1].method == "DELETE"


@pytest.mark.parametrize(
    "status,word",
    [
        (401, "API key"),
        (403, "permission"),
        (429, "rate limit"),
        (500, "unavailable"),
        (302, "unavailable"),
    ],
)
def test_safe_http_errors(status, word):
    transport, seen = service(lambda body: httpx.Response(status, text=SYNTHETIC_KEY))
    with pytest.raises(SarjError, match=word) as error:
        with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
            client.call_read("getCall", {"call_id": CALL})
    assert SYNTHETIC_KEY not in str(error.value)
    assert seen[-1].method == "DELETE"
    assert client._client.is_closed


@pytest.mark.parametrize(
    "response",
    [
        {"jsonrpc": "2.0", "id": 2, "error": {"message": SYNTHETIC_KEY}},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "result": {"isError": True, "content": [{"text": SYNTHETIC_KEY}]},
        },
        {"jsonrpc": "2.0", "id": 99, "result": {}},
    ],
)
def test_rpc_failures_never_copy_remote_error(response):
    transport, seen = service(lambda body: httpx.Response(200, json=response))
    with pytest.raises(SarjError) as error:
        with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
            client.call_read("getCall", {"call_id": CALL})
    assert SYNTHETIC_KEY not in str(error.value)
    assert seen[-1].method == "DELETE"


def test_timeout_and_size_quota_close_sessions():
    def timeout(body):
        raise httpx.ReadTimeout(SYNTHETIC_KEY)

    transport, seen = service(timeout)
    with pytest.raises(SarjError, match="timed out") as error:
        with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
            client.call_read("getCall", {"call_id": CALL})
    assert SYNTHETIC_KEY not in str(error.value)
    assert seen[-1].method == "DELETE"
    transport, seen = service(
        lambda body: httpx.Response(
            200,
            headers={"Content-Type": "application/json"},
            content=b"x" * (2 * 1024 * 1024 + 1),
        )
    )
    with pytest.raises(SarjError, match="two-MiB"):
        with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
            client.call_read("getCall", {"call_id": CALL})
    assert seen[-1].method == "DELETE"


def test_overall_deadline_and_no_write_request():
    transport, seen = service()
    now = [0.0]
    with SarjMCPClient(SYNTHETIC_KEY, transport=transport, clock=lambda: now[0]) as client:
        with pytest.raises(SarjError, match="four"):
            client.call_read("createCall", {})
        assert len(seen) == 2
        now[0] = 31.0
        with pytest.raises(SarjError, match="deadline"):
            client.call_read("getCall", {"call_id": CALL})
    assert seen[-1].method == "DELETE"


def test_json_text_fallback_preserves_null():
    transport, _ = service(
        lambda body: rpc(
            2,
            {
                "content": [{"type": "text", "text": json.dumps(RESULT)}],
            },
        )
    )
    with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
        assert client.call_read("getCallAnalysis", {"call_id": CALL}) == RESULT


def test_initialize_failure_closes_http_client():
    transport = httpx.MockTransport(lambda request: httpx.Response(401, text=SYNTHETIC_KEY))
    client = SarjMCPClient(SYNTHETIC_KEY, transport=transport)
    with pytest.raises(SarjError):
        with client:
            pass
    assert client._client.is_closed


def test_cooperative_deadline_interrupts_slow_response_and_closes(monkeypatch):
    monkeypatch.setattr(client_module, "DEADLINE_SECONDS", 0.02)

    def slow(body):
        sleep(0.1)
        return rpc(2, {"structuredContent": RESULT})

    transport, seen = service(slow)
    with pytest.raises(SarjError, match="deadline"):
        with SarjMCPClient(SYNTHETIC_KEY, transport=transport) as client:
            client.call_read("getCall", {"call_id": CALL})
    assert seen[-1].method == "DELETE"
    assert client._client.is_closed
