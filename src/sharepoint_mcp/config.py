"""Configuración del sitio y de la convención de nombres (config/sharepoint.yaml)."""

import re
from pathlib import Path
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from sharepoint_mcp.errors import SharePointError


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def _regex(value: str | None) -> str | None:
    if value is not None:
        try:
            re.compile(value)
        except re.error as exc:
            raise ValueError(f"regex inválida: {value!r}") from exc
    return value


class Nivel(_Model):
    nombre: str
    patron: str | None = None
    valores: list[str] | None = None
    descripcion: str = ""

    @field_validator("patron")
    @classmethod
    def check_patron(cls, value: str | None) -> str | None:
        return _regex(value)

    @model_validator(mode="after")
    def una_regla(self) -> "Nivel":
        if (self.patron is None) == (self.valores is None):
            raise ValueError(f"el nivel {self.nombre!r} necesita `patron` o `valores`, no ambos")
        return self

    def acepta(self, nombre: str) -> bool:
        if self.valores is not None:
            return nombre in self.valores
        return re.fullmatch(self.patron, nombre) is not None


class Convencion(_Model):
    estructura: list[Nivel] = Field(default_factory=list)
    carpeta_patron: str | None = None
    archivo_patron: str | None = None
    extensiones: list[str] = Field(default_factory=list)
    ejemplos: list[str] = Field(default_factory=list)

    @field_validator("carpeta_patron", "archivo_patron")
    @classmethod
    def check_patrones(cls, value: str | None) -> str | None:
        return _regex(value)


class Config(_Model):
    sitio: str
    biblioteca: str
    raiz: str = ""
    origenes_locales: list[Path] = Field(default_factory=list)
    permitir_eliminar: bool = False
    convencion: Convencion = Field(default_factory=Convencion)

    @field_validator("sitio")
    @classmethod
    def check_sitio(cls, value: str) -> str:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        if parts.scheme != "https" or not host.endswith(".sharepoint.com"):
            raise ValueError("sitio debe ser https://<tenant>.sharepoint.com/sites/<sitio>")
        return value.rstrip("/")

    @field_validator("raiz")
    @classmethod
    def check_raiz(cls, value: str) -> str:
        value = value.strip("/")
        if value and any(p in ("", ".", "..") for p in value.split("/")):
            raise ValueError("raiz no puede tener segmentos vacíos, '.' ni '..'")
        return value

    @field_validator("origenes_locales")
    @classmethod
    def check_origenes(cls, value: list[Path]) -> list[Path]:
        if any(not p.is_absolute() for p in value):
            raise ValueError("origenes_locales deben ser rutas absolutas")
        return value

    @property
    def raiz_partes(self) -> list[str]:
        return self.raiz.split("/") if self.raiz else []


def load_config(path: Path) -> Config:
    try:
        return Config.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    except (OSError, yaml.YAMLError, ValidationError) as exc:
        raise SharePointError(
            "configuracion_invalida", f"No se pudo leer una configuración válida en {path}: {exc}"
        ) from exc
