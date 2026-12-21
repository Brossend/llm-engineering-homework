"""Портативная конфигурация MCP клиента и модели OpenRouter."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from langchain_core.messages import ToolMessage
from langchain_mcp_adapters.client import MultiServerMCPClient

from src.utils.secrets import openrouter_key

ROOT = Path(__file__).resolve().parents[1]
SERVER_FILE = str((ROOT / "mcp-server.py").resolve())


def client_setup(*, transport="stdio", prompt_version="v1", data_dir=None, http_url=None):
    if transport == "stdio":
        env = os.environ.copy()
        env.update({"MCP_TRANSPORT": "stdio", "PROMPT_VERSION": prompt_version})
        if data_dir is not None:
            env["MCP_DATA_DIR"] = str(Path(data_dir).resolve())
        main = {"transport": "stdio", "command": sys.executable,
                "args": [SERVER_FILE], "env": env}
    elif transport == "http":
        main = {"transport": "http", "url": http_url or "http://127.0.0.1:8765/mcp"}
    else:
        raise ValueError(f"Неизвестный транспорт {transport}")
    connections = {"main": main}
    # Необязательный интернет-поиск из исходного проекта. Нужен установленный uvx.
    if os.getenv("DZ6_ENABLE_WEB_SEARCH", "0") == "1":
        connections["web_search"] = {
            "transport": "stdio", "command": "uvx", "args": ["duckduckgo-mcp-server"]
        }
    return MultiServerMCPClient(connections)


def model_setup():
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        model=os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini"),
        base_url="https://openrouter.ai/api/v1",
        api_key=openrouter_key(),
        temperature=0.1, max_tokens=450, timeout=60, max_retries=1,
    )


def get_tools_used(response):
    """Возвращает только реально выполненные MCP инструменты из ToolMessage."""
    return [
        {"name": m.name, "result": str(m.content)[:700], "tool_call_id": m.tool_call_id}
        for m in response.get("messages", []) if isinstance(m, ToolMessage)
    ]


def get_resource_content(resources, uri="entry-weather-example://weather-letter"):
    for blob in resources:
        if str(blob.metadata.get("uri", "")) == uri:
            return blob.as_string()
    raise ValueError(f"Ресурс не найден: {uri}")
