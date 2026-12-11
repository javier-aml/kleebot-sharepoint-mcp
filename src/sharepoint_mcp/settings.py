"""Configuración del proceso. El MCP arranca sin credenciales; se exigen al llamar a Graph."""

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from azure.core.exceptions import AzureError, ClientAuthenticationError
from azure.identity import CertificateCredential, ClientSecretCredential

from sharepoint_mcp.errors import SharePointError

REPO_ROOT = Path(__file__).resolve().parents[2]  # src/sharepoint_mcp/
GRAPH_SCOPE = "https://graph.microsoft.com/.default"


@dataclass(frozen=True)
class Settings:
    config_path: Path
    tenant_id: str = ""
    client_id: str = ""
    client_secret: str = field(default="", repr=False)
    certificate_path: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        def value(name: str) -> str:
            return os.environ.get(f"SHAREPOINT_{name}", "").strip()

        config_path = Path(value("CONFIG") or REPO_ROOT / "config" / "sharepoint.yaml")
        if not config_path.is_absolute():
            raise ValueError("SHAREPOINT_CONFIG debe ser una ruta absoluta")
        return cls(
            config_path=config_path,
            tenant_id=value("TENANT_ID"),
            client_id=value("CLIENT_ID"),
            client_secret=value("CLIENT_SECRET"),
            certificate_path=value("CERTIFICATE_PATH"),
        )


def _check_private(path: Path) -> None:
    try:
        info = path.lstat()
    except OSError as exc:
        raise SharePointError("configuracion", "No se pudo leer el certificado.") from exc
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise SharePointError(
            "configuracion", "El certificado debe ser un archivo normal, tuyo y con permisos 0600."
        )


def _credential(settings: Settings):
    if not settings.tenant_id or not settings.client_id:
        raise SharePointError(
            "configuracion", "Faltan SHAREPOINT_TENANT_ID o SHAREPOINT_CLIENT_ID en el .env."
        )
    if bool(settings.client_secret) == bool(settings.certificate_path):
        raise SharePointError(
            "configuracion",
            "Define solo una: SHAREPOINT_CERTIFICATE_PATH o SHAREPOINT_CLIENT_SECRET.",
        )
    if settings.client_secret:
        return ClientSecretCredential(
            settings.tenant_id, settings.client_id, settings.client_secret
        )
    _check_private(Path(settings.certificate_path))
    return CertificateCredential(
        settings.tenant_id, settings.client_id, certificate_path=settings.certificate_path
    )


def token_provider(settings: Settings) -> Callable[[], str]:
    """Devuelve una función que entrega el token; azure-identity lo guarda en memoria."""
    credential = None

    def get_token() -> str:
        nonlocal credential
        try:
            if credential is None:
                credential = _credential(settings)
            return credential.get_token(GRAPH_SCOPE).token
        except ClientAuthenticationError as exc:
            raise SharePointError(
                "credencial_invalida", "Entra rechazó la credencial de la aplicación."
            ) from exc
        except AzureError as exc:
            raise SharePointError("sin_conexion", "No se pudo obtener el token de Entra.") from exc
        except ValueError as exc:
            raise SharePointError(
                "configuracion", "El tenant, la aplicación o el certificado no son válidos."
            ) from exc

    return get_token
