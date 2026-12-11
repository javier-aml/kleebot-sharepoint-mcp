"""Arranca el servidor como lo harían Claude Code, Codex u OpenCode: proceso hijo por stdio."""

import sys

import pytest
import yaml
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

pytestmark = pytest.mark.anyio


async def test_arranca_por_stdio_sin_credenciales(tmp_path, config):
    path = tmp_path / "sharepoint.yaml"
    path.write_text(yaml.safe_dump(config.model_dump(mode="json")))
    transport = StdioTransport(
        command=sys.executable,
        args=["-m", "sharepoint_mcp.server"],
        env={"SHAREPOINT_CONFIG": str(path)},
    )
    async with Client(transport) as client:
        tools = await client.list_tools()
        conv = await client.call_tool("convencion", {})
    assert len(tools) == 12
    assert conv.structured_content["biblioteca"] == "Documentos"
