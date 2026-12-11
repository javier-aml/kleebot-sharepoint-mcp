"""Cliente mínimo de Microsoft Graph: token, reintentos, paginación, errores y subida por sesión.

No conoce reglas de negocio: eso vive en service.py.
"""

import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from sharepoint_mcp.errors import SharePointError
from sharepoint_mcp.hashing import QuickXorHash

logger = logging.getLogger(__name__)

GRAPH_HOST = "graph.microsoft.com"
GRAPH = f"https://{GRAPH_HOST}/v1.0"
RETRY_STATUSES = frozenset({429, 503, 504})
MAX_ATTEMPTS = 4
MAX_RETRY_SECONDS = 30
MAX_PAGES = 50
# Graph exige bloques múltiplos de 320 KiB y de menos de 60 MiB.
CHUNK_UNIT = 320 * 1024
DEFAULT_CHUNK = CHUNK_UNIT * 32  # 10 MiB


def _is_https(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.hostname) and parts.username is None


def _is_graph(url: str) -> bool:
    return _is_https(url) and urlsplit(url).netloc.lower() == GRAPH_HOST


def _retry_delay(response: httpx.Response, attempt: int) -> int:
    value = response.headers.get("Retry-After", "")
    seconds = int(value) if value.isascii() and value.isdigit() else 2**attempt
    return min(seconds, MAX_RETRY_SECONDS)


def _error(response: httpx.Response) -> SharePointError:
    status = response.status_code
    try:
        code = str(response.json().get("error", {}).get("code", ""))
    except ValueError:
        code = ""
    # Nunca la URL ni el cuerpo completo: pueden traer rutas o enlaces firmados.
    logger.warning(
        "Graph status=%s code=%s request-id=%s", status, code, response.headers.get("request-id")
    )
    if status == 401:
        return SharePointError("credencial_invalida", "Graph rechazó el token.")
    if status == 403:
        return SharePointError(
            "sin_permiso", "Graph negó el acceso (403): revisa el permiso de la app sobre el sitio."
        )
    if status == 404:
        return SharePointError("no_encontrado", "No existe esa ruta o elemento.")
    if status == 409:
        return SharePointError("ya_existe", "Ya existe un elemento con ese nombre en el destino.")
    if status == 412:
        return SharePointError("cambio_concurrente", "Alguien cambió el elemento; vuelve a leerlo.")
    if status == 423:
        return SharePointError("bloqueado", "El archivo está bloqueado o desprotegido por otro.")
    if status == 429:
        return SharePointError("limite_graph", "Graph limitó las peticiones; espera.")
    if status == 507:
        return SharePointError("sin_espacio", "El sitio no tiene espacio suficiente.")
    return SharePointError("error_graph", f"Graph respondió con estado {status} ({code}).")


class GraphClient:
    def __init__(
        self,
        get_token: Callable[[], str],
        *,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep=asyncio.sleep,
    ) -> None:
        self._get_token = get_token
        self._sleep = sleep
        # Sin seguir redirecciones: el token solo viaja a graph.microsoft.com.
        self._http = httpx.AsyncClient(
            transport=transport,
            timeout=httpx.Timeout(120, connect=30),
            follow_redirects=False,
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def request(
        self,
        method: str,
        path_or_url: str,
        *,
        params: dict[str, str] | None = None,
        json: Any = None,
        content: bytes | None = None,
        headers: dict[str, str] | None = None,
        ok: tuple[int, ...] = (200, 201, 202, 204),
    ) -> httpx.Response:
        """Petición con reintentos ante 429/503/504. Rutas relativas van a Graph v1.0."""
        url = path_or_url if path_or_url.startswith("https://") else GRAPH + path_or_url
        if not _is_https(url):
            raise SharePointError("respuesta_invalida", "URL no permitida.")
        attempt = 0
        while True:
            request_headers = dict(headers or {})
            if _is_graph(url):
                token = await asyncio.to_thread(self._get_token)
                request_headers["Authorization"] = f"Bearer {token}"
            try:
                response = await self._http.request(
                    method, url, params=params, json=json, content=content, headers=request_headers
                )
            except httpx.HTTPError as exc:
                raise SharePointError("sin_conexion", "No se pudo conectar con Graph.") from exc
            attempt += 1
            if response.status_code in RETRY_STATUSES and attempt < MAX_ATTEMPTS:
                await self._sleep(_retry_delay(response, attempt))
                continue
            if response.status_code not in ok:
                raise _error(response)
            return response

    async def json(self, method: str, path: str, **kwargs) -> dict[str, Any]:
        response = await self.request(method, path, **kwargs)
        if response.status_code == 204 or not response.content:
            return {}
        try:
            data = response.json()
        except ValueError as exc:
            raise SharePointError("respuesta_invalida", "Graph no devolvió JSON válido.") from exc
        if not isinstance(data, dict):
            raise SharePointError("respuesta_invalida", "Graph no devolvió un objeto JSON.")
        return data

    async def get_all(self, path: str, params: dict[str, str] | None = None) -> list[dict]:
        """Todas las páginas o un error: nunca una lista incompleta."""
        items: list[dict] = []
        next_url: str | None = path
        for _ in range(MAX_PAGES):
            page = await self.json("GET", next_url, params=params)
            params = None  # nextLink ya trae los parámetros
            value = page.get("value")
            if not isinstance(value, list):
                raise SharePointError("respuesta_invalida", "Graph no devolvió una lista.")
            items.extend(value)
            next_url = page.get("@odata.nextLink")
            if not next_url:
                return items
            if not _is_graph(next_url):
                raise SharePointError("respuesta_invalida", "nextLink fuera de Graph.")
        raise SharePointError("demasiados_resultados", f"Hay más de {MAX_PAGES} páginas.")

    async def upload_session(
        self, upload_url: str, path: Path, size: int, chunk: int = DEFAULT_CHUNK
    ) -> tuple[dict[str, Any], str]:
        """Sube un archivo grande a una sesión ya creada. Devuelve el driveItem y su QuickXorHash.

        uploadUrl es pre-autenticada (otro host): request() no le pone el token.
        """
        if chunk % CHUNK_UNIT:
            raise ValueError("chunk debe ser múltiplo de 320 KiB")
        hasher = QuickXorHash()
        offset = 0
        try:
            with path.open("rb") as handle:
                while offset < size:
                    data = handle.read(chunk)
                    if not data:
                        raise SharePointError("cambio_local", "El archivo local se acortó.")
                    hasher.update(data)
                    end = offset + len(data) - 1
                    response = await self.request(
                        "PUT",
                        upload_url,
                        content=data,
                        headers={"Content-Range": f"bytes {offset}-{end}/{size}"},
                        ok=(200, 201, 202),
                    )
                    offset = end + 1
            if response.status_code not in (200, 201):
                raise SharePointError("subida_incompleta", "Graph no confirmó la subida.")
            return response.json(), hasher.digest_b64()
        except BaseException:
            # Cancela la sesión para no dejar bloques huérfanos; si falla, Graph la expira.
            try:
                await self.request("DELETE", upload_url, ok=(204, 404))
            except SharePointError:
                pass
            raise
