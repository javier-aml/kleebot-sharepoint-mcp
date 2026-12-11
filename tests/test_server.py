import httpx
import pytest
from fastmcp import Client

from sharepoint_mcp.server import build_server
from sharepoint_mcp.settings import Settings

pytestmark = pytest.mark.anyio

ESPERADAS = {
    "convencion", "validar_nombres", "explorar", "info", "versiones", "planear_subida",
    "estado_trabajo", "aplicar_plan", "crear_carpeta", "mover", "restaurar_version", "eliminar",
}  # fmt: skip


@pytest.fixture
def server(fake, config, tmp_path):
    return build_server(
        Settings(config_path=tmp_path / "no-se-usa.yaml"),
        config=config,
        transport=httpx.MockTransport(fake.handler),
        get_token=lambda: "token",
    )


async def test_herramientas_y_anotaciones(server):
    async with Client(server) as client:
        tools = {t.name: t for t in await client.list_tools()}
    assert set(tools) == ESPERADAS
    assert tools["eliminar"].annotations.destructive_hint is True
    assert tools["explorar"].annotations.read_only_hint is True


async def test_errores_llegan_como_tool_error(server):
    async with Client(server) as client:
        result = await client.call_tool(
            "planear_subida",
            {"origen_local": "/etc/passwd", "destino": "ACME"},
            raise_on_error=False,
        )
        assert result.is_error and "origen_no_permitido" in result.content[0].text
        conv = await client.call_tool("convencion", {})
        assert conv.structured_content["raiz"] == "Clientes"
