# sharepoint-mcp

Servidor MCP local (stdio) que administra una carpeta (`raiz`) de una biblioteca de SharePoint por
Microsoft Graph. Obliga la estructura y la nomenclatura de `config/sharepoint.yaml`. Solo sube
archivos de las carpetas locales permitidas y nunca borra de forma definitiva.

```text
Claude Code / Codex / OpenCode
   │ stdio (JSON-RPC por stdin/stdout)
server.py      tools: valida argumentos y traduce errores
   │
service.py     raíz, convención, allowlist local, planear -> aplicar
   │
graph.py       token, reintentos, paginación, sesiones de subida
   │
Microsoft Graph -> SharePoint
```

!!! warning "La credencial está al alcance del agente"
    Por stdio, el MCP corre con tu usuario: un agente puede leer `.env` y llamar a Graph sin
    pasar por las reglas. Acota el permiso de la app a un solo sitio (`Sites.Selected`). Para
    datos sensibles, corre el servidor como otro usuario y por HTTP.

## Herramientas

| Herramienta | Tipo | Qué hace |
| --- | --- | --- |
| `convencion` | lectura | Estructura, patrones, extensiones, ejemplos y carpetas locales permitidas |
| `validar_nombres` | lectura | Revisa rutas propuestas y sugiere una limpieza mecánica |
| `explorar` | lectura | Árbol bajo una ruta (profundidad 1 a 3, máximo 500 elementos) |
| `info` | lectura | Metadatos y columnas de la biblioteca |
| `versiones` | lectura | Historial de versiones de un archivo |
| `planear_subida` | lectura | Plan de subida: nuevo, existe o invalido por archivo |
| `estado_trabajo` | lectura | Avance de `aplicar_plan` |
| `aplicar_plan` | escritura | Ejecuta el plan en segundo plano y verifica `quickXorHash` |
| `crear_carpeta` | escritura | Crea carpetas válidas; idempotente |
| `mover` | escritura | Mueve o renombra dentro de la raíz; nunca reemplaza |
| `restaurar_version` | escritura | Crea una versión nueva con el contenido de una anterior |
| `eliminar` | destructiva | Archivo o carpeta vacía a la papelera; solo con `permitir_eliminar: true` |

Las rutas son relativas a `raiz` y usan `/`. Un plan se aplica una sola vez y vive en memoria:
si se cierra el agente, se pierden los planes y los trabajos en curso quedan `interrumpido`.

Lo que Graph permite y aún no está expuesto, en [graph.md](graph.md).

## Instalación

Los pasos completos (uv, Entra ID, `.env`, configuración y registro en Claude Code, Codex y
OpenCode) están en el [README](../README.md).

## Desarrollo

```bash
uv run pytest
uvx ruff@0.17.5 check . && uvx ruff@0.17.5 format --check .
```

Las pruebas usan un Graph falso en memoria (`tests/conftest.py`) y una prueba arranca el servidor
por stdio, como lo hacen los clientes. Ninguna toca la red.
