"""Unit tests for the You.com search client (mocked HTTP, no network)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import requests

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.clients.search.youcom_client import YOUCOM_MCP_URL, YOUCOM_SEARCH_URL, YouComClient  # noqa: E402
from core.clients.search_client import SearchClient  # noqa: E402

SEARCH_PAYLOAD = {
    "results": {
        "web": [
            {"url": "https://a.example", "title": "A", "description": "desc a", "snippets": ["s1"]},
            {"url": "https://b.example", "title": "B", "snippets": ["s1", "s2"]},
        ],
        "news": [{"url": "https://n.example", "title": "N", "description": "news n"}],
    }
}
EXPECTED = [
    {"url": "https://a.example", "markdown": "desc a", "title": "A"},
    {"url": "https://b.example", "markdown": "s1\ns2", "title": "B"},
    {"url": "https://n.example", "markdown": "news n", "title": "N"},
]


def rpc(result=None, error=None, id=1):
    message = {"jsonrpc": "2.0", "id": id}
    if error is not None:
        message["error"] = error
    else:
        message["result"] = result
    return json.dumps(message)


def tool_result(payload=None, text=None, is_error=False):
    result = {"content": [{"type": "text", "text": text or json.dumps(payload)}], "isError": is_error}
    return result


def response(text="", json_body=None, status=200):
    mock = MagicMock()
    mock.text = text
    mock.json.return_value = json_body
    if status >= 400:
        mock.raise_for_status.side_effect = requests.HTTPError(f"{status} error")
    return mock


@pytest.fixture(autouse=True)
def no_env_key(monkeypatch):
    monkeypatch.delenv("YDC_API_KEY", raising=False)


def search(client, query="q", timeout=15000):
    return asyncio.run(client.search(query, timeout))


def test_keyed_request_uses_search_api_with_header():
    client = YouComClient(api_key="test-key", rate_limit=0)
    with patch(
        "core.clients.search.youcom_client.requests.get", return_value=response(json_body=SEARCH_PAYLOAD)
    ) as get:
        result = search(client, "hello", timeout=5000)

    assert result == {"data": EXPECTED}
    get.assert_called_once()
    assert get.call_args.args[0] == YOUCOM_SEARCH_URL
    assert get.call_args.kwargs["headers"] == {"X-API-Key": "test-key"}
    assert get.call_args.kwargs["params"] == {"query": "hello", "count": 10}
    assert get.call_args.kwargs["timeout"] == 5


def test_key_is_read_from_environment(monkeypatch):
    monkeypatch.setenv("YDC_API_KEY", "env-key")
    client = YouComClient(rate_limit=0)
    with patch(
        "core.clients.search.youcom_client.requests.get", return_value=response(json_body=SEARCH_PAYLOAD)
    ) as get:
        search(client)

    assert get.call_args.kwargs["headers"] == {"X-API-Key": "env-key"}


def test_keyed_http_error_returns_empty():
    client = YouComClient(api_key="test-key", rate_limit=0)
    with patch("core.clients.search.youcom_client.requests.get", return_value=response(status=401)):
        assert search(client) == {"data": []}


def test_keyed_timeout_returns_empty():
    client = YouComClient(api_key="test-key", rate_limit=0)
    with patch("core.clients.search.youcom_client.requests.get", side_effect=requests.Timeout("slow")):
        assert search(client) == {"data": []}


def test_keyed_missing_results_returns_empty():
    client = YouComClient(api_key="test-key", rate_limit=0)
    with patch("core.clients.search.youcom_client.requests.get", return_value=response(json_body={})):
        assert search(client) == {"data": []}


def test_keyless_json_response_uses_mcp_without_key():
    client = YouComClient(rate_limit=0)
    body = rpc(result={"structuredContent": SEARCH_PAYLOAD, **tool_result(SEARCH_PAYLOAD)})
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text=body)) as post:
        result = search(client, "hello", timeout=8000)

    assert result == {"data": EXPECTED}
    assert post.call_args.args[0] == YOUCOM_MCP_URL
    headers = post.call_args.kwargs["headers"]
    assert headers["Accept"] == "application/json, text/event-stream"
    assert "X-API-Key" not in headers
    assert post.call_args.kwargs["timeout"] == 8
    assert post.call_args.kwargs["json"]["method"] == "tools/call"
    assert post.call_args.kwargs["json"]["params"] == {
        "name": "you-search",
        "arguments": {"query": "hello", "count": 10},
    }


def test_keyless_falls_back_to_text_content():
    client = YouComClient(rate_limit=0)
    body = rpc(result=tool_result(SEARCH_PAYLOAD))
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text=body)):
        assert search(client) == {"data": EXPECTED}


def test_keyless_sse_response_skips_notifications():
    client = YouComClient(rate_limit=0)
    notification = json.dumps({"jsonrpc": "2.0", "method": "notifications/message", "params": {}})
    body = (
        f"event: message\ndata: {notification}\n\nevent: message\ndata: {rpc(result=tool_result(SEARCH_PAYLOAD))}\n\n"
    )
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text=body)):
        assert search(client) == {"data": EXPECTED}


def test_keyless_sse_payload_split_over_data_lines():
    client = YouComClient(rate_limit=0)
    pretty = json.dumps(json.loads(rpc(result=tool_result(SEARCH_PAYLOAD))), indent=1)
    body = "event: message\n" + "".join(f"data: {line}\n" for line in pretty.splitlines()) + "\n"
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text=body)):
        assert search(client) == {"data": EXPECTED}


def test_keyless_jsonrpc_error_returns_empty():
    client = YouComClient(rate_limit=0)
    body = rpc(error={"code": -32602, "message": "bad params"})
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text=body)):
        assert search(client) == {"data": []}


def test_keyless_tool_error_returns_empty():
    client = YouComClient(rate_limit=0)
    body = rpc(result=tool_result(text="rate limited", is_error=True))
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text=body)):
        assert search(client) == {"data": []}


def test_keyless_malformed_body_returns_empty():
    client = YouComClient(rate_limit=0)
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(text="not json")):
        assert search(client) == {"data": []}


def test_keyless_http_429_returns_empty():
    client = YouComClient(rate_limit=0)
    with patch("core.clients.search.youcom_client.requests.post", return_value=response(status=429)):
        assert search(client) == {"data": []}


def test_keyless_timeout_returns_empty():
    client = YouComClient(rate_limit=0)
    with patch("core.clients.search.youcom_client.requests.post", side_effect=requests.Timeout("slow")):
        assert search(client) == {"data": []}


def test_search_client_registers_youcom():
    client = SearchClient(client_type="YouCom", api_key="test-key", rate_limit=0)
    assert isinstance(client._implementation, YouComClient)
    assert client.client_type == "youcom"
    with patch("core.clients.search.youcom_client.requests.get", return_value=response(json_body=SEARCH_PAYLOAD)):
        assert search(client) == {"data": EXPECTED}


def test_search_client_still_rejects_unknown_type():
    with pytest.raises(ValueError):
        SearchClient(client_type="nope")
