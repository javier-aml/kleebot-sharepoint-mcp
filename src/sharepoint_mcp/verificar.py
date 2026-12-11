"""`sharepoint-verificar`: prueba credenciales y configuración sin escribir nada en SharePoint.

No es parte del MCP: corre en la terminal y por eso sí imprime en stdout.
"""

import asyncio
import sys

from sharepoint_mcp.config import load_config
from sharepoint_mcp.errors import SharePointError
from sharepoint_mcp.graph import GraphClient
from sharepoint_mcp.service import DocumentService
from sharepoint_mcp.settings import Settings, token_provider


async def _verificar() -> int:
    settings = Settings.from_env()
    config = load_config(settings.config_path)
    print(f"Configuración: {settings.config_path}")
    graph = GraphClient(token_provider(settings))
    service = DocumentService(graph, config)
    try:
        await asyncio.to_thread(token_provider(settings))
        print("Token de Entra ID: ok")
        await service.explorar("", profundidad=1)
        print(f"Sitio {config.sitio}, biblioteca {config.biblioteca!r}: ok")
        print(f"Raíz {config.raiz or '(toda la biblioteca)'!r}: ok, se puede leer")
        faltan = [str(p) for p in config.origenes_locales if not p.is_dir()]
        if faltan:
            print(f"Aviso: no existen estas carpetas locales: {', '.join(faltan)}")
        return 0
    except SharePointError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        await graph.close()


def main() -> None:
    try:
        sys.exit(asyncio.run(_verificar()))
    except SharePointError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
