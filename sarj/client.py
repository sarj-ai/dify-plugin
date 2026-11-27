"""A bounded Streamable HTTP MCP client for the fixed Sarj service.

No arbitrary URL, redirects, cookie persistence, retries, external commands, or
write tools are supported. Each invocation owns and closes its HTTP/MCP session.
"""

import json
import time
from collections.abc import Callable
from typing import Any

import httpx
from gevent import Timeout

from sarj.inputs import READ_TOOLS, SarjError, api_key

ENDPOINT = "https://platform-api.sarj.ai/api/v1/mcp"
PROTOCOL = "2025-11-25"
SUPPORTED_PROTOCOLS = frozenset({"2024-11-05", "2025-03-26", "2025-06-18", PROTOCOL})
DEADLINE_SECONDS = 30.0
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
MAX_EVENTS = 200


def _status_error(status: int) -> SarjError:
    if status == 401:
        return SarjError("Sarj rejected this API key. Check or replace the provider credential.")
    if status == 403:
        return SarjError("Sarj denied this read. Check calls:read and organization permissions.")
    if status == 404:
        return SarjError("The requested Sarj resource is unavailable to this account.")
    if status == 429:
        return SarjError("Sarj rate limit reached. Try again later.")
    return SarjError("Sarj is temporarily unavailable. Try again later.")


class SarjMCPClient:
    def __init__(
        self,
        key: str,
        *,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self._deadline = clock() + DEADLINE_SECONDS
        self._headers = {
            "Authorization": "Bearer " + api_key(key),
            "Accept": "application/json, text/event-stream",
        }
        self._session_id: str | None = None
        self._client = httpx.Client(
            follow_redirects=False,
            trust_env=False,
            transport=transport,
            timeout=httpx.Timeout(10.0, connect=5.0),
        )

    def _remaining(self) -> float:
        remaining = self._deadline - self._clock()
        if remaining <= 0:
            raise SarjError("Sarj read exceeded its 30-second deadline.")
        return remaining

    def _timeout(self) -> httpx.Timeout:
        remaining = self._remaining()
        return httpx.Timeout(min(10.0, remaining), connect=min(5.0, remaining))

    def __enter__(self) -> "SarjMCPClient":
        try:
            result = self._request(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": PROTOCOL,
                        "capabilities": {},
                        "clientInfo": {"name": "sarj-dify-plugin", "version": "0.1.0"},
                    },
                },
                1,
            )
            version = result.get("protocolVersion")
            if not isinstance(version, str) or version not in SUPPORTED_PROTOCOLS:
                raise SarjError("Sarj returned an unsupported MCP protocol version.")
            self._headers["MCP-Protocol-Version"] = version
            self._request({"jsonrpc": "2.0", "method": "notifications/initialized"}, None)
            return self
        except BaseException:
            self.close()
            raise

    def __exit__(self, *_: Any) -> None:
        self.close()

    def close(self) -> None:
        try:
            if self._session_id and not self._client.is_closed:
                # Session termination is best effort, with a separate two-second cleanup bound.
                try:
                    with Timeout(2.0, False):
                        with self._client.stream(
                            "DELETE",
                            ENDPOINT,
                            headers=self._headers,
                            timeout=2.0,
                        ):
                            pass
                except httpx.HTTPError:
                    pass
        finally:
            self._session_id = None
            self._headers.pop("Authorization", None)
            self._client.close()

    @staticmethod
    def _rpc(data: Any, expected_id: int, *, allow_other: bool = False) -> dict[str, Any] | None:
        if not isinstance(data, dict) or data.get("jsonrpc") != "2.0":
            raise SarjError("Sarj returned an invalid MCP response.")
        if type(data.get("id")) is not int or data["id"] != expected_id:
            if allow_other:
                return None
            raise SarjError("Sarj returned an unexpected MCP response identifier.")
        if "error" in data:
            raise SarjError("Sarj could not complete this read. Check the inputs and permissions.")
        result = data.get("result")
        if not isinstance(result, dict):
            raise SarjError("Sarj returned an invalid MCP result.")
        return result

    def _decode_sse(self, data: bytes, expected_id: int) -> dict[str, Any] | None:
        try:
            text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeDecodeError:
            # A chunk may end inside a Unicode code point; decode after the next chunk.
            return None
        events = text.split("\n\n")[:-1]
        if len(events) > MAX_EVENTS:
            raise SarjError("Sarj returned too many MCP events.")
        for event in events:
            payload = "\n".join(
                line[5:].removeprefix(" ") for line in event.split("\n") if line.startswith("data:")
            )
            if not payload:
                continue
            try:
                decoded = json.loads(payload)
            except (ValueError, RecursionError):
                raise SarjError("Sarj returned an invalid MCP event.") from None
            result = self._rpc(decoded, expected_id, allow_other=True)
            if result is not None:
                return result
        return None

    def _request(self, payload: dict[str, Any], expected_id: int | None) -> dict[str, Any]:
        # Dify's SDK uses cooperative gevent I/O. Bound the entire operation as
        # well as individual HTTP waits, including a server that trickles data.
        with Timeout(self._remaining(), SarjError("Sarj read exceeded its 30-second deadline.")):
            return self._request_within_deadline(payload, expected_id)

    def _request_within_deadline(
        self, payload: dict[str, Any], expected_id: int | None
    ) -> dict[str, Any]:
        try:
            with self._client.stream(
                "POST",
                ENDPOINT,
                json=payload,
                headers=self._headers,
                timeout=self._timeout(),
            ) as response:
                if not 200 <= response.status_code < 300:
                    raise _status_error(response.status_code)
                if payload["method"] == "initialize":
                    session_id = response.headers.get("Mcp-Session-Id")
                    if session_id:
                        if len(session_id) > 256 or any(
                            ord(char) < 33 or ord(char) > 126 for char in session_id
                        ):
                            raise SarjError("Sarj returned an invalid MCP session identifier.")
                        self._session_id = session_id
                        self._headers["Mcp-Session-Id"] = session_id
                if expected_id is None:
                    return {}
                content_type = response.headers.get("content-type", "").split(";")[0].lower()
                if content_type not in ("application/json", "text/event-stream"):
                    raise SarjError("Sarj returned an unsupported MCP response type.")
                data = bytearray()
                for chunk in response.iter_bytes():
                    self._remaining()
                    data.extend(chunk)
                    if len(data) > MAX_RESPONSE_BYTES:
                        raise SarjError(
                            "Sarj response exceeded the two-MiB limit. Narrow the request."
                        )
                    if content_type == "text/event-stream":
                        result = self._decode_sse(bytes(data), expected_id)
                        if result is not None:
                            return result
                self._remaining()
                if content_type == "text/event-stream":
                    raise SarjError("Sarj ended the MCP stream before returning a complete result.")
                try:
                    decoded = json.loads(data)
                except (ValueError, RecursionError):
                    raise SarjError("Sarj returned an invalid JSON response.") from None
                result = self._rpc(decoded, expected_id)
                if result is None:
                    raise SarjError("Sarj returned no MCP result.")
                return result
        except httpx.TimeoutException:
            raise SarjError("Sarj read timed out. Try again later.") from None
        except httpx.HTTPError:
            raise SarjError("Could not connect securely to Sarj. Try again later.") from None

    def check_credentials(self) -> None:
        result = self._request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}, 2)
        tools = result.get("tools")
        if not isinstance(tools, list):
            raise SarjError("Sarj returned an invalid tool catalog.")
        names = {
            tool["name"]
            for tool in tools
            if isinstance(tool, dict) and isinstance(tool.get("name"), str)
        }
        if not READ_TOOLS <= names:
            raise SarjError("This Sarj account does not expose all four required call-read tools.")

    def call_read(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool not in READ_TOOLS:
            raise SarjError("This plugin supports only its four documented call-read tools.")
        result = self._request(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            },
            2,
        )
        if result.get("isError"):
            raise SarjError("Sarj could not complete this read. Check the inputs and permissions.")
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        content = result.get("content")
        if isinstance(content, list):
            texts = [
                item["text"]
                for item in content
                if isinstance(item, dict)
                and item.get("type") == "text"
                and isinstance(item.get("text"), str)
            ]
            if len(texts) == 1:
                try:
                    decoded = json.loads(texts[0])
                    if isinstance(decoded, dict):
                        return decoded
                except (ValueError, RecursionError):
                    pass
            if texts:
                return {"content": [{"type": "text", "text": text} for text in texts]}
        raise SarjError("Sarj returned an unsupported call-read result.")
