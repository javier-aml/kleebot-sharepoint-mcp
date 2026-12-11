# Qué permite Microsoft Graph en SharePoint

Revisado el 2026-12-10 contra la documentación de Microsoft Graph v1.0. Recuperar de la papelera de SharePoint no se puede por Graph v1.0: se hace desde la interfaz de SharePoint. Todo opera sobre
`/drives/{drive-id}/items/{item-id}` o por ruta con `/drives/{drive-id}/root:/{ruta}:`.

## Archivos y carpetas

| Acción | Endpoint | En el MCP |
| --- | --- | --- |
| Listar contenido | `GET …/children` | `explorar` |
| Metadatos | `GET …` (con `$expand=listItem($expand=fields)` para columnas) | `info` |
| Crear carpeta | `POST …/children` con `folder: {}` | `crear_carpeta` |
| Subir hasta 250 MB | `PUT …:/{nombre}:/content` (se usa hasta 4 MiB) | `aplicar_plan` |
| Subir archivo grande | `POST …/createUploadSession` + bloques múltiplos de 320 KiB | `aplicar_plan` |
| Reemplazar contenido | Mismo PUT con `conflictBehavior=replace`: crea versión nueva | `si_existe=nueva_version` |
| Renombrar / mover | `PATCH …` con `name` y `parentReference` | `mover` |
| Copiar dentro de SharePoint | `POST …/copy` (asíncrono, URL de monitoreo; no conserva columnas ni permisos; máximo 30,000 elementos) | pendiente |
| Descargar | `GET …/content` (redirige a URL pre-autenticada) | pendiente |
| Eliminar a papelera | `DELETE …` (204; `If-Match` evita borrar algo que cambió) | `eliminar` |
| Eliminar definitivo | `POST …/permanentDelete` | no se expone |
| Restaurar de papelera | No en v1.0: `POST …/restore` es solo para OneDrive personal; la papelera del sitio solo en beta | no disponible |
| Buscar | `GET /drives/{id}/root/search(q='…')` | pendiente |
| Cambios desde la última vez | `GET …/delta` | pendiente |
| Vista previa / miniaturas | `POST …/preview`, `GET …/thumbnails` | pendiente |
| Convertir a PDF | `GET …/content?format=pdf` | pendiente |

## Versiones

| Acción | Endpoint | En el MCP |
| --- | --- | --- |
| Listar versiones | `GET …/versions` | `versiones` |
| Contenido de una versión | `GET …/versions/{id}/content` | pendiente |
| Restaurar una versión | `POST …/versions/{id}/restoreVersion` (crea otra, no borra) | `restaurar_version` |
| Integridad | `file.hashes.quickXorHash` comparado con el hash local | `aplicar_plan` |
| Desproteger / proteger | `POST …/checkout`, `…/checkin`, `…/discardCheckout` | pendiente |

Graph v1.0 no tiene método para borrar una versión concreta. La retención de versiones la configura la
biblioteca, no esta API.

## Metadatos y permisos

| Acción | Endpoint | En el MCP |
| --- | --- | --- |
| Columnas personalizadas | `PATCH /sites/{id}/lists/{id}/items/{id}/fields` | pendiente |
| Compartir con enlace | `POST …/createLink` | no se expone |
| Invitar personas | `POST …/invite` | no se expone |
| Ver permisos | `GET …/permissions` | pendiente |

| Etiquetas de retención y de confidencialidad | `retentionLabel`, `assignSensitivityLabel` | no se expone |

Compartir no se expone: un agente no debería poder abrir acceso a terceros.

## Permiso de la aplicación (app-only)

| Permiso | Alcance |
| --- | --- |
| `Sites.Selected` | Un sitio completo, con sus subsitios |
| `Lists.SelectedOperations.Selected` | Una lista o biblioteca |
| `ListItems.SelectedOperations.Selected` | Elementos, carpetas o archivos |
| `Files.SelectedOperations.Selected` | Archivos o carpetas de una biblioteca |

Para que funcione se necesitan tres cosas. Si falta cualquiera, la app no tiene acceso:

1. Consentimiento de admin en Entra ID.
2. Asignación explícita sobre el recurso (por ejemplo `POST /sites/{id}/permissions` con rol
   `write`).
3. Un token que lleve el permiso.

Los roles posibles son `read`, `write`, `owner` y `fullcontrol`. Los cuatro permisos funcionan
app-only. Asignar un permiso a una lista, carpeta o archivo rompe la herencia de ese recurso.

Recomendado: `Sites.Selected` con `write` sobre un solo sitio. Si la biblioteca es lo único que
se necesita, `Lists.SelectedOperations.Selected` acota más.
