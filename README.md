# sharepoint-mcp

MCP local (stdio) para administrar una carpeta de SharePoint desde Claude Code, Codex u OpenCode,
respetando la estructura y la nomenclatura del sitio. Las herramientas y la arquitectura están en
[docs/index.md](docs/index.md). Lo que permite Microsoft Graph está en [docs/graph.md](docs/graph.md).

Todo el proyecto usa [uv](https://docs.astral.sh/uv/): instala Python, las dependencias y corre
el servidor, las pruebas y el lint. No hace falta `pip` ni `venv`.

## Instalación

### 1. uv y dependencias

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh   # solo si no tienes uv
cd <repo>
uv sync                                           # instala Python 3.12 y las dependencias
uv run pytest                                     # 25 pruebas, sin red
```

### 2. Registro de la app en Entra ID

Necesitas una cuenta con rol **Global Administrator** o **Privileged Role Administrator** para el
consentimiento (paso 2.4), y ser administrador de SharePoint o dueño del sitio para el paso 2.6.

1. **Crear el registro.** En <https://entra.microsoft.com>, ve a **Identity → Applications → App
   registrations → New registration**.
   - Name: `sharepoint-mcp`
   - Supported account types: **Accounts in this organizational directory only** (single tenant)
   - Redirect URI: vacío
   - **Register**
2. **Copiar los ids.** En **Overview** copia **Application (client) ID** y **Directory (tenant)
   ID**. Los vas a usar en el paso 3.
3. **Agregar el permiso.** En **API permissions → Add a permission → Microsoft Graph →
   Application permissions**, busca y marca **`Sites.Selected`** y presiona **Add permissions**.
   Si aparece `User.Read` (delegado), puedes quitarlo.
4. **Dar el consentimiento.** Presiona **Grant admin consent for <tenant>**. El estado debe quedar
   en verde: *Granted*.
5. **Agregar la credencial.** Elige una:
   - **Certificado (recomendado).** Genéralo en tu máquina:

     ```bash
     mkdir -p ~/.config/kleebot && cd ~/.config/kleebot
     openssl req -x509 -newkey rsa:2048 -nodes -days 365 \
       -keyout sharepoint-mcp.key -out sharepoint-mcp.crt -subj "/CN=sharepoint-mcp"
     cat sharepoint-mcp.key sharepoint-mcp.crt > sharepoint-mcp.pem
     chmod 600 sharepoint-mcp.key sharepoint-mcp.pem && rm sharepoint-mcp.key
     ```

     En **Certificates & secrets → Certificates → Upload certificate**, sube
     `sharepoint-mcp.crt`. Es solo la parte pública. **Nunca subas el `.pem`**, porque contiene la
     llave privada.
   - **Secreto.** En **Certificates & secrets → Client secrets → New client secret**, ponle
     descripción y caducidad, y copia la columna **Value** en ese momento: no se vuelve a mostrar.
     No copies **Secret ID**, que no sirve como credencial.
6. **Dar acceso a un solo sitio.** `Sites.Selected` por sí solo no da acceso a nada: hay que
   asignar la app a un sitio. Usa una de estas dos formas:
   - **PnP PowerShell:**

     ```powershell
     Connect-PnPOnline -Url https://<tenant>-admin.sharepoint.com -Interactive -ClientId <app-de-PnP>
     Grant-PnPAzureADAppSitePermission -AppId <CLIENT_ID> -DisplayName "sharepoint-mcp" `
       -Site https://<tenant>.sharepoint.com/sites/<Sitio> -Permissions Write
     ```

   - **Graph Explorer** (<https://developer.microsoft.com/graph/graph-explorer>), con sesión de
     admin y el permiso delegado `Sites.FullControl.All` consentido:

     ```http
     GET https://graph.microsoft.com/v1.0/sites/<tenant>.sharepoint.com:/sites/<Sitio>?$select=id
     ```

     Con el `id` que devuelve:

     ```http
     POST https://graph.microsoft.com/v1.0/sites/<site-id>/permissions
     Content-Type: application/json

     {
       "roles": ["write"],
       "grantedToIdentities": [
         { "application": { "id": "<CLIENT_ID>", "displayName": "sharepoint-mcp" } }
       ]
     }
     ```

   El rol `write` basta para crear, subir, mover, versionar y mandar a la papelera. No uses
   `owner` ni `fullcontrol`.

### 3. Variables de entorno (`.env`)

El repositorio ya trae `.env` vacío con permisos `0600`, y Git lo ignora. Llénalo con comillas
simples:

| Variable | Qué poner | De dónde sale |
| --- | --- | --- |
| `SHAREPOINT_TENANT_ID` | GUID del tenant | Entra → App registrations → `sharepoint-mcp` → Overview → *Directory (tenant) ID* |
| `SHAREPOINT_CLIENT_ID` | GUID de la app | Misma pantalla → *Application (client) ID* |
| `SHAREPOINT_CERTIFICATE_PATH` | Ruta absoluta al `.pem` con llave y certificado, por ejemplo `/home/javier/.config/kleebot/sharepoint-mcp.pem` | Paso 2.5, opción certificado |
| `SHAREPOINT_CLIENT_SECRET` | El *Value* del secreto | Paso 2.5, opción secreto |
| `SHAREPOINT_CONFIG` | Opcional. Ruta absoluta a otro YAML | Por defecto, `config/sharepoint.yaml` |

Define **solo una** de `SHAREPOINT_CERTIFICATE_PATH` o `SHAREPOINT_CLIENT_SECRET`; si están las
dos, el servidor no arranca. El `.pem` debe ser tuyo y tener permisos `0600`.

### 4. Sitio y convención (`config/sharepoint.yaml`)

Ya existe una copia de `config/sharepoint.example.yaml`, que Git ignora. Ajusta:

- `sitio`: la URL del sitio, por ejemplo `https://<tenant>.sharepoint.com/sites/<Sitio>`.
- `biblioteca`: el nombre de la biblioteca tal como lo devuelve Graph. Suele ser `Documentos` o
  `Documents`. Si te equivocas, `sharepoint-verificar` te lista las que hay.
- `raiz`: la carpeta dentro de la biblioteca que el MCP puede administrar. Nada fuera de ella.
- `origenes_locales`: las carpetas de tu máquina de donde se permite subir.
- `permitir_eliminar`: `false` hasta que confíes en el flujo.
- `convencion`: los niveles de carpeta, los patrones de nombre y las extensiones.

### 5. Verificar

```bash
uv run --env-file .env sharepoint-verificar
```

Debe decir `ok` en el token, el sitio, la biblioteca y la raíz. No escribe nada en SharePoint.

### 6. Registrar el MCP en tu cliente

Hazlo en tu terminal. `<repo>` es la ruta absoluta de este repositorio.

**Claude Code:**

```bash
claude mcp add sharepoint -- uv run --project <repo> --frozen --env-file <repo>/.env sharepoint-mcp
```

**Codex** (`~/.codex/config.toml`):

```toml
[mcp_servers.sharepoint]
command = "uv"
args = ["run", "--project", "<repo>", "--frozen", "--env-file", "<repo>/.env", "sharepoint-mcp"]
startup_timeout_sec = 20
tool_timeout_sec = 60
```

**OpenCode** (`opencode.json`):

```json
{
  "mcp": {
    "sharepoint": {
      "type": "local",
      "command": ["uv", "run", "--project", "<repo>", "--frozen",
                  "--env-file", "<repo>/.env", "sharepoint-mcp"],
      "enabled": true
    }
  }
}
```

### 7. Skill

`skills/sharepoint-archivar/` le enseña al agente qué va en cada carpeta y el flujo planear →
aprobar → aplicar. Está enlazado en `.claude/skills/` (Claude Code; OpenCode también lo lee) y en
`.agents/skills/` (Codex), así que funciona al abrir el agente en este repositorio. Los enlaces
van en Git; si faltan (por ejemplo, en Windows sin `core.symlinks`) o para revisarlos:

```bash
python3 scripts/enlaces.py              # crea los que falten en el repositorio
python3 scripts/enlaces.py --revisar    # solo revisa; código 1 si algo falta o sobra
python3 scripts/enlaces.py --usuario    # también en ~/.claude/skills y ~/.agents/skills
```

Con `--usuario` el skill queda disponible al abrir el agente en cualquier carpeta.

Ajusta `skills/sharepoint-archivar/references/carpetas.md` a tu estructura real.

## Desarrollo

```bash
uv run pytest
uvx ruff@0.17.5 check . && uvx ruff@0.17.5 format --check .
```

!!! warning "La credencial está al alcance del agente"
    Por stdio, el MCP corre con tu usuario: un agente puede leer `.env` y el `.pem` y llamar a
    Graph sin pasar por las reglas del MCP. Por eso el permiso se limita a un sitio con
    `Sites.Selected` y rol `write`. Para datos sensibles, corre el servidor como otro usuario.
