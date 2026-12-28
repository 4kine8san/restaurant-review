"""gemini_mcp_server.py の起動確認。

設定ファイルからの起動と同じく別プロセスで立ち上げ、MCP クライアントで接続する。
Gemini API は呼ばないため、API キーも通信も不要。
"""

import asyncio
import os
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

SERVER = Path(__file__).resolve().parent.parent / "gemini_mcp_server.py"


def _connect() -> Client:
    # 空の値を渡し、backend/.env に実際のキーがあっても使わせない
    env = {**os.environ, "GEMINI_API_KEY": ""}
    return Client(StdioServerParameters(command=sys.executable, args=[str(SERVER)], env=env))


def test_tools_are_listed():
    async def run():
        async with _connect() as client:
            return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in asyncio.run(run())}
    assert set(tools) == {"ask_gemini", "analyze_restaurant", "suggest_tags"}
    assert set(tools["analyze_restaurant"].input_schema["required"]) == {
        "name",
        "genre",
        "score",
        "memo",
    }


def test_missing_api_key_is_reported_as_tool_error():
    async def run():
        async with _connect() as client:
            return await client.call_tool("ask_gemini", {"prompt": "test"})

    result = asyncio.run(run())
    assert result.is_error
