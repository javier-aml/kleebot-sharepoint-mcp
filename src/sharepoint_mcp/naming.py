"""Rutas relativas a la raíz y reglas de nombres: las de SharePoint y las de la convención."""

import re
import unicodedata

from sharepoint_mcp.config import Convencion
from sharepoint_mcp.errors import SharePointError

MAX_RUTA = 400
CARACTERES_INVALIDOS = set('"*:<>?/\\|#%')
RESERVADOS = {
    ".lock", "con", "prn", "aux", "nul", "desktop.ini", "_vti_",
    *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10)),
}  # fmt: skip


def partes(ruta: str) -> list[str]:
    """Ruta relativa con '/' a segmentos. Vacía = la raíz. Nunca sale de la raíz."""
    ruta = ruta.strip().strip("/")
    if len(ruta) > MAX_RUTA:
        raise SharePointError("ruta_invalida", f"La ruta pasa de {MAX_RUTA} caracteres.")
    if not ruta:
        return []
    if "\\" in ruta:
        raise SharePointError("ruta_invalida", "Usa '/' como separador.")
    segmentos = ruta.split("/")
    if any(s in ("", ".", "..") for s in segmentos):
        raise SharePointError("ruta_invalida", "La ruta no puede tener '//', '.' ni '..'.")
    return segmentos


def problemas_sharepoint(nombre: str) -> list[str]:
    problemas = []
    if invalidos := sorted(set(nombre) & CARACTERES_INVALIDOS):
        problemas.append(f"caracteres no permitidos: {' '.join(invalidos)}")
    if nombre != nombre.strip():
        problemas.append("espacios al inicio o al final")
    if nombre.endswith("."):
        problemas.append("termina en punto")
    base = nombre.split(".")[0].lower()
    if nombre.lower() in RESERVADOS or base in RESERVADOS or "_vti_" in nombre.lower():
        problemas.append("nombre reservado por SharePoint")
    if any(unicodedata.category(c) == "Cc" for c in nombre):
        problemas.append("caracteres de control")
    return problemas


def validar(conv: Convencion, segmentos: list[str], es_archivo: bool) -> list[str]:
    """Problemas de una ruta relativa a la raíz. Lista vacía = cumple."""
    problemas: list[str] = []
    carpetas = segmentos[:-1] if es_archivo else segmentos
    for i, carpeta in enumerate(carpetas):
        problemas += [f"{carpeta!r}: {p}" for p in problemas_sharepoint(carpeta)]
        if i < len(conv.estructura):
            nivel = conv.estructura[i]
            if not nivel.acepta(carpeta):
                regla = f"uno de {nivel.valores}" if nivel.valores else f"patrón {nivel.patron}"
                problemas.append(f"{carpeta!r} no es un {nivel.nombre} válido ({regla})")
        elif conv.carpeta_patron and not re.fullmatch(conv.carpeta_patron, carpeta):
            problemas.append(f"carpeta {carpeta!r} no cumple {conv.carpeta_patron}")
    if es_archivo:
        if len(segmentos) <= len(conv.estructura):
            faltan = [n.nombre for n in conv.estructura[len(segmentos) - 1 :]]
            problemas.append(f"el archivo debe ir dentro de: {' / '.join(faltan)}")
        archivo = segmentos[-1]
        problemas += [f"{archivo!r}: {p}" for p in problemas_sharepoint(archivo)]
        ext = archivo.rsplit(".", 1)[-1].lower() if "." in archivo else ""
        if conv.extensiones and ext not in conv.extensiones:
            problemas.append(f"extensión {ext!r} no permitida ({', '.join(conv.extensiones)})")
        if conv.archivo_patron and not re.fullmatch(conv.archivo_patron, archivo):
            problemas.append(f"archivo {archivo!r} no cumple {conv.archivo_patron}")
    return problemas


def sugerir(nombre: str) -> str:
    """Limpieza mecánica: sin acentos ni caracteres raros, espacios a guiones, extensión en
    minúsculas. No inventa fechas ni versiones: eso lo decide el agente con la convención."""
    sin_acentos = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode()
    base, punto, ext = sin_acentos.rpartition(".")
    if not punto:
        base, ext = sin_acentos, ""
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", base.strip()).strip("-")
    base = re.sub(r"-{2,}", "-", base)
    return f"{base}.{ext.lower()}" if ext else base
