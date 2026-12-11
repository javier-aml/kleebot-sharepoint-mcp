"""Lógica de negocio: raíz fija, convención de nombres, carpetas locales permitidas y el flujo
planear -> aplicar. No sabe nada de MCP: server.py (o un día una API REST) solo la llama."""

import asyncio
import logging
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

from sharepoint_mcp import naming
from sharepoint_mcp.config import Config
from sharepoint_mcp.errors import SharePointError
from sharepoint_mcp.graph import DEFAULT_CHUNK, GraphClient
from sharepoint_mcp.hashing import quickxorhash

logger = logging.getLogger(__name__)

SIMPLE_MAX = 4 * 1024 * 1024  # arriba de esto, sesión de subida
CHUNK = DEFAULT_CHUNK
MAX_ARCHIVOS_PLAN = 500
MAX_EXPLORAR = 500
MAX_PLANES = 20
SELECT = (
    "id,name,size,createdDateTime,lastModifiedDateTime,lastModifiedBy,webUrl,eTag,"
    "file,folder,parentReference"
)

SiExiste = Literal["fallar", "omitir", "nueva_version"]


def _q(segmentos: list[str]) -> str:
    return "/".join(quote(s, safe="") for s in segmentos)


@dataclass
class Operacion:
    origen: Path
    destino: list[str]  # relativo a la raíz
    tamano: int
    mtime_ns: int
    estado: str = "nuevo"  # nuevo | existe | invalido
    problemas: list[str] = field(default_factory=list)
    sugerencia: str | None = None

    def resumen(self) -> dict[str, Any]:
        data = {
            "origen": str(self.origen),
            "destino": "/".join(self.destino),
            "tamano": self.tamano,
            "estado": self.estado,
        }
        if self.problemas:
            data["problemas"] = self.problemas
        if self.sugerencia:
            data["sugerencia"] = self.sugerencia
        return data


@dataclass
class Plan:
    id: str
    destino: str
    si_existe: SiExiste
    operaciones: list[Operacion]

    @property
    def aplicable(self) -> bool:
        estados = [op.estado for op in self.operaciones]
        if "invalido" in estados or not estados:
            return False
        return self.si_existe != "fallar" or "existe" not in estados


@dataclass
class Trabajo:
    id: str
    total: int
    estado: str = "en_curso"  # en_curso | completo | con_errores | interrumpido
    hechos: list[dict[str, Any]] = field(default_factory=list)
    errores: list[dict[str, Any]] = field(default_factory=list)
    task: asyncio.Task | None = None

    def resumen(self) -> dict[str, Any]:
        return {
            "trabajo_id": self.id,
            "estado": self.estado,
            "total": self.total,
            "procesados": len(self.hechos) + len(self.errores),
            "hechos": self.hechos,
            "errores": self.errores,
        }


class DocumentService:
    def __init__(self, graph: GraphClient, config: Config) -> None:
        self._graph = graph
        self._config = config
        self._conv = config.convencion
        self._drive_id: str | None = None
        self._drive_lock = asyncio.Lock()
        self._planes: dict[str, Plan] = {}
        self._trabajos: dict[str, Trabajo] = {}
        self._origenes = [p.resolve() for p in config.origenes_locales]

    # ------------------------------------------------------------------ direcciones

    async def _drive(self) -> str:
        async with self._drive_lock:
            if self._drive_id:
                return self._drive_id
            parts = urlsplit(self._config.sitio)
            site_path = f"/sites/{parts.hostname}"
            if parts.path.strip("/"):
                site_path += f":/{_q(parts.path.strip('/').split('/'))}"
            site = await self._graph.json("GET", site_path, params={"$select": "id"})
            drives = await self._graph.get_all(
                f"/sites/{site['id']}/drives", params={"$select": "id,name"}
            )
            for drive in drives:
                if drive.get("name") == self._config.biblioteca:
                    self._drive_id = drive["id"]
                    return self._drive_id
            disponibles = ", ".join(sorted(d.get("name", "") for d in drives))
            raise SharePointError(
                "biblioteca_desconocida",
                f"No existe la biblioteca {self._config.biblioteca!r} (hay: {disponibles}).",
            )

    async def _addr(self, absolutas: list[str], sufijo: str = "") -> str:
        """Dirección de Graph de una ruta absoluta dentro de la biblioteca."""
        drive = await self._drive()
        base = f"/drives/{drive}/root:/{_q(absolutas)}:" if absolutas else f"/drives/{drive}/root"
        return f"{base}/{sufijo}" if sufijo else base

    def _abs(self, relativas: list[str]) -> list[str]:
        return self._config.raiz_partes + relativas

    def _relativa(self, item: dict[str, Any]) -> str:
        """Ruta relativa a la raíz a partir de parentReference.path ('/drives/x/root:/a/b')."""
        padre = item.get("parentReference", {}).get("path", "")
        _, _, padre = padre.partition("root:")
        segmentos = [s for s in padre.strip("/").split("/") if s] + [item.get("name", "")]
        raiz = self._config.raiz_partes
        if segmentos[: len(raiz)] == raiz:
            segmentos = segmentos[len(raiz) :]
        return "/".join(segmentos)

    def _resumen(self, item: dict[str, Any]) -> dict[str, Any]:
        data: dict[str, Any] = {
            "nombre": item.get("name"),
            "ruta": self._relativa(item),
            "tipo": "carpeta" if "folder" in item else "archivo",
            "modificado": item.get("lastModifiedDateTime"),
            "modificado_por": item.get("lastModifiedBy", {}).get("user", {}).get("displayName"),
            "url": item.get("webUrl"),
        }
        if "folder" in item:
            data["elementos"] = item["folder"].get("childCount")
        else:
            data["tamano"] = item.get("size")
            data["quickXorHash"] = item.get("file", {}).get("hashes", {}).get("quickXorHash")
        return data

    async def _get(self, absolutas: list[str]) -> dict[str, Any]:
        return await self._graph.json(
            "GET", await self._addr(absolutas), params={"$select": SELECT}
        )

    async def _existe(self, absolutas: list[str]) -> dict[str, Any] | None:
        try:
            return await self._get(absolutas)
        except SharePointError as exc:
            if exc.code == "no_encontrado":
                return None
            raise

    # ------------------------------------------------------------------ lectura

    def convencion(self) -> dict[str, Any]:
        return {
            "sitio": self._config.sitio,
            "biblioteca": self._config.biblioteca,
            "raiz": self._config.raiz or "(toda la biblioteca)",
            "origenes_locales": [str(p) for p in self._config.origenes_locales],
            "permitir_eliminar": self._config.permitir_eliminar,
            **self._conv.model_dump(exclude_none=True),
        }

    def validar_nombres(self, rutas: list[str], tipo: str) -> list[dict[str, Any]]:
        resultado = []
        for ruta in rutas:
            try:
                segmentos = naming.partes(ruta)
            except SharePointError as exc:
                resultado.append({"ruta": ruta, "valida": False, "problemas": [exc.message]})
                continue
            problemas = naming.validar(self._conv, segmentos, es_archivo=tipo == "archivo")
            entrada: dict[str, Any] = {"ruta": ruta, "valida": not problemas}
            if problemas:
                entrada["problemas"] = problemas
                sugerido = segmentos[:-1] + [naming.sugerir(segmentos[-1])] if segmentos else []
                if sugerido != segmentos and not naming.validar(
                    self._conv, sugerido, es_archivo=tipo == "archivo"
                ):
                    entrada["sugerencia"] = "/".join(sugerido)
            resultado.append(entrada)
        return resultado

    async def explorar(self, ruta: str, profundidad: int = 1) -> dict[str, Any]:
        inicio = naming.partes(ruta)
        elementos: list[dict[str, Any]] = []
        pendientes = [(inicio, 1)]
        truncado = False
        while pendientes:
            relativas, nivel = pendientes.pop(0)
            hijos = await self._graph.get_all(
                await self._addr(self._abs(relativas), "children"),
                params={"$select": SELECT, "$top": "200"},
            )
            for hijo in sorted(hijos, key=lambda h: ("folder" not in h, h.get("name", ""))):
                if len(elementos) >= MAX_EXPLORAR:
                    truncado = True
                    break
                elementos.append(self._resumen(hijo))
                if "folder" in hijo and nivel < profundidad:
                    pendientes.append((relativas + [hijo["name"]], nivel + 1))
        return {"ruta": "/".join(inicio), "elementos": elementos, "truncado": truncado}

    async def info(self, ruta: str) -> dict[str, Any]:
        item = await self._graph.json(
            "GET",
            await self._addr(self._abs(naming.partes(ruta))),
            params={"$select": SELECT, "$expand": "listItem($expand=fields)"},
        )
        data = self._resumen(item)
        campos = item.get("listItem", {}).get("fields", {})
        data["columnas"] = {
            k: v for k, v in campos.items() if not k.startswith(("@", "_")) and k != "id"
        }
        return data

    async def versiones(self, ruta: str) -> dict[str, Any]:
        absolutas = self._abs(naming.partes(ruta))
        item = await self._get(absolutas)
        if "folder" in item:
            raise SharePointError("no_es_archivo", "Las carpetas no tienen versiones.")
        drive = await self._drive()
        versiones = await self._graph.get_all(f"/drives/{drive}/items/{item['id']}/versions")
        return {
            "ruta": self._relativa(item),
            "versiones": [
                {
                    "version": v.get("id"),
                    "modificado": v.get("lastModifiedDateTime"),
                    "modificado_por": v.get("lastModifiedBy", {})
                    .get("user", {})
                    .get("displayName"),
                    "tamano": v.get("size"),
                }
                for v in versiones
            ],
        }

    # ------------------------------------------------------------------ escritura

    async def _asegurar_carpetas(
        self, absolutas: list[str], cache: dict[tuple[str, ...], str] | None = None
    ) -> str:
        """Crea las carpetas que falten y devuelve el id de la última."""
        cache = {} if cache is None else cache
        drive = await self._drive()
        padre_id: str | None = None
        for i in range(len(absolutas) + 1):
            clave = tuple(absolutas[:i])
            if clave in cache:
                padre_id = cache[clave]
                continue
            item = await self._existe(list(clave))
            if item is None:
                try:
                    item = await self._graph.json(
                        "POST",
                        f"/drives/{drive}/items/{padre_id}/children",
                        json={
                            "name": clave[-1],
                            "folder": {},
                            "@microsoft.graph.conflictBehavior": "fail",
                        },
                    )
                except SharePointError as exc:
                    if exc.code != "ya_existe":
                        raise
                    item = await self._get(list(clave))
            if "folder" not in item:
                raise SharePointError("no_es_carpeta", f"{'/'.join(clave)} es un archivo.")
            padre_id = cache[clave] = item["id"]
        assert padre_id is not None
        return padre_id

    def _validar_o_fallar(self, relativas: list[str], es_archivo: bool) -> None:
        if problemas := naming.validar(self._conv, relativas, es_archivo):
            raise SharePointError("nombre_invalido", "; ".join(problemas))

    async def crear_carpeta(self, ruta: str) -> dict[str, Any]:
        relativas = naming.partes(ruta)
        if not relativas:
            raise SharePointError("ruta_invalida", "Indica la carpeta a crear.")
        self._validar_o_fallar(relativas, es_archivo=False)
        await self._asegurar_carpetas(self._abs(relativas))
        return self._resumen(await self._get(self._abs(relativas)))

    async def mover(self, origen: str, destino: str) -> dict[str, Any]:
        """Mueve y/o renombra dentro de la raíz. No reemplaza si el destino existe."""
        rel_origen, rel_destino = naming.partes(origen), naming.partes(destino)
        if not rel_origen or not rel_destino:
            raise SharePointError("ruta_invalida", "No se puede mover la raíz.")
        if rel_destino[: len(rel_origen)] == rel_origen:
            raise SharePointError("ruta_invalida", "No se puede mover una carpeta dentro de sí.")
        item = await self._get(self._abs(rel_origen))
        self._validar_o_fallar(rel_destino, es_archivo="folder" not in item)
        padre = await self._existe(self._abs(rel_destino[:-1]))
        if padre is None or "folder" not in padre:
            raise SharePointError(
                "destino_inexistente", "La carpeta de destino no existe: créala antes."
            )
        drive = await self._drive()
        movido = await self._graph.json(
            "PATCH",
            f"/drives/{drive}/items/{item['id']}",
            json={"name": rel_destino[-1], "parentReference": {"id": padre["id"]}},
            headers={"If-Match": item["eTag"]} if item.get("eTag") else None,
        )
        return self._resumen(movido)

    async def eliminar(self, ruta: str) -> dict[str, Any]:
        """Manda un archivo o una carpeta vacía a la papelera del sitio. Nunca borra definitivo."""
        if not self._config.permitir_eliminar:
            raise SharePointError(
                "eliminar_desactivado", "permitir_eliminar está en false en la configuración."
            )
        relativas = naming.partes(ruta)
        if not relativas:
            raise SharePointError("ruta_invalida", "No se puede eliminar la raíz.")
        item = await self._get(self._abs(relativas))
        if item.get("folder", {}).get("childCount"):
            raise SharePointError("carpeta_no_vacia", "Solo se eliminan carpetas vacías.")
        drive = await self._drive()
        await self._graph.request(
            "DELETE",
            f"/drives/{drive}/items/{item['id']}",
            headers={"If-Match": item["eTag"]} if item.get("eTag") else None,
            ok=(204,),
        )
        return {"ruta": "/".join(relativas), "eliminado": True, "papelera": True}

    async def restaurar_version(self, ruta: str, version: str) -> dict[str, Any]:
        """Crea una versión nueva con el contenido de una anterior. No borra ninguna."""
        item = await self._get(self._abs(naming.partes(ruta)))
        drive = await self._drive()
        await self._graph.request(
            "POST",
            f"/drives/{drive}/items/{item['id']}/versions/{quote(version, safe='')}/restoreVersion",
            ok=(204,),
        )
        return {"ruta": self._relativa(item), "restaurada": version}

    # ------------------------------------------------------------------ planear -> aplicar

    def _local(self, origen: str) -> Path:
        ruta = Path(origen).expanduser()
        if not ruta.is_absolute():
            raise SharePointError("ruta_local_invalida", "El origen debe ser una ruta absoluta.")
        try:
            real = ruta.resolve(strict=True)
        except OSError as exc:
            raise SharePointError("ruta_local_invalida", "El origen no existe.") from exc
        if not any(real.is_relative_to(raiz) for raiz in self._origenes):
            raise SharePointError(
                "origen_no_permitido", "El origen no está dentro de origenes_locales."
            )
        return real

    def _archivos_locales(self, origen: Path) -> list[tuple[Path, list[str]]]:
        if origen.is_file():
            return [(origen, [origen.name])]
        archivos = []
        for carpeta, subcarpetas, nombres in os.walk(origen, followlinks=False):
            subcarpetas[:] = sorted(d for d in subcarpetas if not d.startswith("."))
            base = Path(carpeta)
            for nombre in sorted(nombres):
                ruta = base / nombre
                if nombre.startswith(".") or ruta.is_symlink() or not ruta.is_file():
                    continue
                archivos.append((ruta, list(ruta.relative_to(origen).parts)))
                if len(archivos) > MAX_ARCHIVOS_PLAN:
                    raise SharePointError(
                        "demasiados_archivos", f"Más de {MAX_ARCHIVOS_PLAN} archivos: divide."
                    )
        return archivos

    async def planear_subida(
        self, origen: str, destino: str, si_existe: SiExiste = "fallar"
    ) -> dict[str, Any]:
        local = self._local(origen)
        base = naming.partes(destino)
        operaciones = []
        for ruta, sub in self._archivos_locales(local):
            stat = ruta.stat()
            op = Operacion(ruta, base + sub, stat.st_size, stat.st_mtime_ns)
            op.problemas = naming.validar(self._conv, op.destino, es_archivo=True)
            if op.problemas:
                op.estado = "invalido"
                sugerido = naming.sugerir(op.destino[-1])
                if not naming.validar(self._conv, op.destino[:-1] + [sugerido], es_archivo=True):
                    op.sugerencia = "/".join(op.destino[:-1] + [sugerido])
            else:
                existente = await self._existe(self._abs(op.destino))
                if existente is not None:
                    if "folder" in existente:
                        op.estado = "invalido"
                        op.problemas = ["en el destino hay una carpeta con ese nombre"]
                    else:
                        op.estado = "existe"
            operaciones.append(op)
        plan = Plan(secrets.token_hex(8), "/".join(base), si_existe, operaciones)
        if len(self._planes) >= MAX_PLANES:
            self._planes.pop(next(iter(self._planes)))
        self._planes[plan.id] = plan
        conteo = {e: sum(op.estado == e for op in operaciones) for e in ("nuevo", "existe")}
        return {
            "plan_id": plan.id,
            "destino": plan.destino,
            "si_existe": si_existe,
            "total": len(operaciones),
            "nuevos": conteo["nuevo"],
            "existentes": conteo["existe"],
            "invalidos": sum(op.estado == "invalido" for op in operaciones),
            "aplicable": plan.aplicable,
            "operaciones": [op.resumen() for op in operaciones],
        }

    def aplicar_plan(self, plan_id: str) -> dict[str, Any]:
        plan = self._planes.get(plan_id)
        if plan is None:
            raise SharePointError("plan_desconocido", "No existe ese plan o ya se aplicó.")
        if not plan.aplicable:
            raise SharePointError(
                "plan_no_aplicable",
                "El plan tiene inválidos o conflictos con si_existe=fallar: corrige y replanea.",
            )
        trabajo = Trabajo(secrets.token_hex(8), total=len(plan.operaciones))
        trabajo.task = asyncio.create_task(self._ejecutar(plan, trabajo))
        del self._planes[plan_id]  # un plan se aplica una sola vez, y solo si arrancó
        self._trabajos[trabajo.id] = trabajo
        return trabajo.resumen()

    def estado_trabajo(self, trabajo_id: str) -> dict[str, Any]:
        trabajo = self._trabajos.get(trabajo_id)
        if trabajo is None:
            raise SharePointError("trabajo_desconocido", "No existe ese trabajo en esta sesión.")
        return trabajo.resumen()

    async def _ejecutar(self, plan: Plan, trabajo: Trabajo) -> None:
        cache: dict[tuple[str, ...], str] = {}
        try:
            for op in plan.operaciones:
                ruta = "/".join(op.destino)
                if op.estado == "existe" and plan.si_existe == "omitir":
                    trabajo.hechos.append({"ruta": ruta, "accion": "omitido"})
                    continue
                try:
                    item = await self._subir(op, plan.si_existe, cache)
                except SharePointError as exc:
                    trabajo.errores.append(
                        {"ruta": ruta, "codigo": exc.code, "mensaje": exc.message}
                    )
                    continue
                except OSError:
                    trabajo.errores.append(
                        {"ruta": ruta, "codigo": "error_local", "mensaje": "No se pudo leer."}
                    )
                    continue
                accion = "nueva_version" if op.estado == "existe" else "subido"
                trabajo.hechos.append({"ruta": ruta, "accion": accion, "url": item.get("webUrl")})
            trabajo.estado = "con_errores" if trabajo.errores else "completo"
        except asyncio.CancelledError:
            trabajo.estado = "interrumpido"
            raise
        except Exception:
            logger.exception("trabajo %s falló", trabajo.id)
            trabajo.estado = "con_errores"
            trabajo.errores.append({"codigo": "error_interno", "mensaje": "Falló el trabajo."})

    async def _subir(
        self, op: Operacion, si_existe: SiExiste, cache: dict[tuple[str, ...], str]
    ) -> dict[str, Any]:
        stat = op.origen.stat()
        if (stat.st_size, stat.st_mtime_ns) != (op.tamano, op.mtime_ns):
            raise SharePointError("cambio_local", "El archivo cambió después de planear: replanea.")
        padre_id = await self._asegurar_carpetas(self._abs(op.destino[:-1]), cache)
        drive = await self._drive()
        nombre = quote(op.destino[-1], safe="")
        conflicto = "replace" if si_existe == "nueva_version" else "fail"
        if op.tamano <= SIMPLE_MAX:
            data = op.origen.read_bytes()
            if len(data) != op.tamano:
                raise SharePointError("cambio_local", "El archivo cambió al leerlo.")
            item = await self._graph.json(
                "PUT",
                f"/drives/{drive}/items/{padre_id}:/{nombre}:/content",
                params={"@microsoft.graph.conflictBehavior": conflicto},
                content=data,
                headers={"Content-Type": "application/octet-stream"},
            )
            local_hash = quickxorhash(data)
        else:
            sesion = await self._graph.json(
                "POST",
                f"/drives/{drive}/items/{padre_id}:/{nombre}:/createUploadSession",
                json={"item": {"@microsoft.graph.conflictBehavior": conflicto}},
            )
            item, local_hash = await self._graph.upload_session(
                sesion["uploadUrl"], op.origen, op.tamano, CHUNK
            )
        remoto = item.get("file", {}).get("hashes", {}).get("quickXorHash")
        if remoto and remoto != local_hash:
            raise SharePointError(
                "hash_distinto", "SharePoint guardó un contenido distinto al local."
            )
        return item

    async def close(self) -> None:
        tareas = [t.task for t in self._trabajos.values() if t.task and not t.task.done()]
        for tarea in tareas:
            tarea.cancel()
        await asyncio.gather(*tareas, return_exceptions=True)
