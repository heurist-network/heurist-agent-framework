import asyncio
import json
import os
from typing import Optional

import requests

from .base_search_client import BaseSearchClient, SearchResponse

YOUCOM_SEARCH_URL = "https://ydc-index.io/v1/search"
YOUCOM_MCP_URL = "https://api.you.com/mcp/free"
MCP_REQUEST_ID = 1


class YouComClient(BaseSearchClient):
    """
    You.com implementation of the search client.
    With an API key (api_key argument or YDC_API_KEY) it uses the Search API.
    Without one it falls back to the keyless You.com MCP endpoint.
    """

    def __init__(self, api_key: str = "", api_url: Optional[str] = None, rate_limit: int = 1):
        super().__init__(api_key or os.environ.get("YDC_API_KEY", ""), api_url, rate_limit)
        self.base_url = api_url or YOUCOM_SEARCH_URL

    async def search(self, query: str, timeout: int = 15000) -> SearchResponse:
        """Search using You.com in a thread pool to keep it async."""
        try:
            await self._apply_rate_limiting()

            make_request = self._make_keyed_request if self.api_key else self._make_keyless_request
            response = await asyncio.get_event_loop().run_in_executor(None, lambda: make_request(query, timeout))

            return {"data": self._format_results(response)}

        except Exception as e:
            print(f"Error searching with You.com: {e}")
            return {"data": []}

    def _make_keyed_request(self, query: str, timeout: int) -> dict:
        """Make synchronous request to the You.com Search API."""
        response = requests.get(
            self.base_url,
            params={"query": query, "count": 10},
            headers={"X-API-Key": self.api_key},
            timeout=timeout / 1000,
        )
        response.raise_for_status()
        return response.json()

    def _make_keyless_request(self, query: str, timeout: int) -> dict:
        """Make a stateless JSON-RPC tools/call to the keyless You.com MCP endpoint."""
        payload = {
            "jsonrpc": "2.0",
            "id": MCP_REQUEST_ID,
            "method": "tools/call",
            "params": {"name": "you-search", "arguments": {"query": query, "count": 10}},
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

        response = requests.post(YOUCOM_MCP_URL, json=payload, headers=headers, timeout=timeout / 1000)
        response.raise_for_status()

        message = self._parse_mcp_message(response.text)
        if "error" in message:
            raise RuntimeError(f"You.com MCP error: {message['error'].get('message', message['error'])}")

        result = message["result"]
        if result.get("isError"):
            raise RuntimeError(f"You.com MCP tool error: {result['content'][0]['text'][:200]}")
        if "structuredContent" in result:
            return result["structuredContent"]
        return json.loads(result["content"][0]["text"])

    @staticmethod
    def _parse_mcp_message(body: str) -> dict:
        """Pick the JSON-RPC response out of a JSON or SSE (text/event-stream) body."""
        stripped = body.strip()
        if stripped.startswith("{"):
            payloads = [stripped]
        else:
            # An SSE event can spread its payload over several "data:" lines
            payloads, data_lines = [], []
            for line in body.splitlines() + [""]:
                if line.startswith("data:"):
                    data_lines.append(line[5:].lstrip())
                elif not line.strip() and data_lines:
                    payloads.append("\n".join(data_lines))
                    data_lines = []

        for payload in payloads:
            try:
                message = json.loads(payload)
            except ValueError:
                continue
            # Server notifications carry no id and can arrive before the response
            if message.get("id") == MCP_REQUEST_ID and ("result" in message or "error" in message):
                return message
        raise RuntimeError("No JSON-RPC response found in You.com MCP reply")

    @staticmethod
    def _format_results(response: dict) -> list:
        """Map You.com web results to the shared url/markdown/title shape; news fills in after web."""
        results = response.get("results", {})
        formatted_results = []
        for result in results.get("web", []) + results.get("news", []):
            formatted_results.append(
                {
                    "url": result.get("url", ""),
                    "markdown": result.get("description") or "\n".join(result.get("snippets", [])),
                    "title": result.get("title", ""),
                }
            )
        return formatted_results
