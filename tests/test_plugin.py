"""Load real SDK declarations and invoke the public tool/provider entry points offline."""

import json

import httpx
import pytest
from dify_plugin import DifyPluginEnv, ToolProvider
from dify_plugin.core.plugin_registration import PluginRegistration
from dify_plugin.errors.tool import ToolProviderCredentialValidationError

import provider.sarj_ai as provider_module
import sarj.tool as tool_module
from sarj.client import ENDPOINT, PROTOCOL, SarjMCPClient
from sarj.inputs import READ_TOOLS

KEY = "synthetic-sdk-test-key"
CALL = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def registration():
    return PluginRegistration(DifyPluginEnv())


def client_factory(seen, *, status=200):
    def handle(request):
        assert str(request.url) == ENDPOINT
        assert request.headers["Authorization"] == "Bearer " + KEY
        if request.method == "DELETE":
            seen.append("DELETE")
            return httpx.Response(204)
        body = json.loads(request.content)
        seen.append(body)
        if body["method"] == "initialize":
            result = {"protocolVersion": PROTOCOL}
        elif body["method"] == "notifications/initialized":
            return httpx.Response(202)
        elif status != 200:
            return httpx.Response(status, text=KEY)
        elif body["method"] == "tools/list":
            result = {"tools": [{"name": tool} for tool in READ_TOOLS]}
        else:
            result = {"structuredContent": {"data": {"id": CALL, "analysis": None}, "meta": {}}}
        return httpx.Response(
            200,
            json={"jsonrpc": "2.0", "id": body["id"], "result": result},
            headers={"Mcp-Session-Id": "synthetic-sdk-session"},
        )

    def factory(key):
        return SarjMCPClient(key, transport=httpx.MockTransport(handle))

    return factory


def test_sdk_loads_exactly_four_tools_and_secret_credential(registration):
    config, provider, tools = registration.tools_mapping["sarj_ai"]
    assert set(tools) == {"list_calls", "get_call", "get_call_transcript", "get_call_analysis"}
    assert {cls.backend_tool for _, cls in tools.values()} == READ_TOOLS
    credential = next(item for item in config.credentials_schema if item.name == "api_key")
    assert credential.type.value == "secret-input"
    assert credential.required
    assert issubclass(provider, ToolProvider)
    assert {asset.filename for asset in registration.files} == {"icon.png"}


@pytest.mark.parametrize(
    "name", ["list_calls", "get_call", "get_call_transcript", "get_call_analysis"]
)
def test_sdk_tool_entry_points_use_validated_read_rpc(registration, monkeypatch, name):
    seen = []
    monkeypatch.setattr(tool_module, "SarjMCPClient", client_factory(seen))
    _, _, tools = registration.tools_mapping["sarj_ai"]
    _, cls = tools[name]
    tool = cls.from_credentials({"api_key": KEY})
    arguments = {"limit": 1} if name == "list_calls" else {"call_id": CALL}
    messages = list(tool.invoke(arguments))
    assert len(messages) == 1
    assert messages[0].type.value == "json"
    assert messages[0].message.json_object["data"]["analysis"] is None
    call = seen[2]
    assert call["method"] == "tools/call"
    assert call["params"] == {"name": cls.backend_tool, "arguments": arguments}
    assert seen[-1] == "DELETE"


def test_provider_validation_only_reads_catalog(monkeypatch):
    seen = []
    monkeypatch.setattr(provider_module, "SarjMCPClient", client_factory(seen))
    provider_module.SarjAIProvider().validate_credentials({"api_key": KEY})
    assert seen[2]["method"] == "tools/list"
    assert seen[-1] == "DELETE"


def test_sdk_errors_are_sanitized_and_sessions_close(registration, monkeypatch):
    seen = []
    factory = client_factory(seen, status=403)
    monkeypatch.setattr(tool_module, "SarjMCPClient", factory)
    monkeypatch.setattr(provider_module, "SarjMCPClient", factory)
    _, _, tools = registration.tools_mapping["sarj_ai"]
    tool = tools["get_call"][1].from_credentials({"api_key": KEY})
    with pytest.raises(ValueError, match="permissions") as error:
        list(tool.invoke({"call_id": CALL}))
    assert KEY not in str(error.value)
    assert seen[-1] == "DELETE"
    with pytest.raises(ToolProviderCredentialValidationError, match="permissions") as error:
        provider_module.SarjAIProvider().validate_credentials({"api_key": KEY})
    assert KEY not in str(error.value)
    assert seen[-1] == "DELETE"


def test_sdk_rejects_extra_parameters_before_network(registration, monkeypatch):
    seen = []
    monkeypatch.setattr(tool_module, "SarjMCPClient", client_factory(seen))
    _, _, tools = registration.tools_mapping["sarj_ai"]
    tool = tools["get_call"][1].from_credentials({"api_key": KEY})
    with pytest.raises(ValueError, match="Unsupported"):
        list(tool.invoke({"call_id": CALL, "url": "https://example.invalid"}))
    assert not seen
