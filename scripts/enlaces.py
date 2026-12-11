#!/usr/bin/env python3
"""Crea y revisa los enlaces simbólicos que dejan el repositorio listo para cualquier agente.

Enlaces del repositorio (van en Git; un clon normal ya los trae, salvo en Windows sin
``core.symlinks``):

- ``CLAUDE.md`` -> ``AGENTS.md``: Claude Code lee ``CLAUDE.md``; Codex y OpenCode, ``AGENTS.md``.
- ``.claude/skills/<skill>`` y ``.agents/skills/<skill>`` -> ``skills/<skill>``, para cada carpeta
  de ``skills/`` con ``SKILL.md``: Claude Code y OpenCode leen ``.claude/skills``; Codex,
  ``.agents/skills``.

Con ``--usuario``, además, cada skill en ``~/.claude/skills`` y ``~/.agents/skills``, para usarlo
al abrir el agente en cualquier carpeta.

Nunca reemplaza un archivo, una carpeta o un enlace que apunte a otro lado: lo reporta como
``conflicto``. ``--revisar`` no cambia nada y termina con código 1 si algo falta o sobra.
``--limpiar`` quita los enlaces de ``.claude/skills`` y ``.agents/skills`` que apuntan a un skill
que ya no existe.

    python3 scripts/enlaces.py              # crea los que falten
    python3 scripts/enlaces.py --usuario    # y los de ~/.claude y ~/.agents
    python3 scripts/enlaces.py --revisar    # solo revisa
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CARPETAS_DE_SKILLS = (".claude/skills", ".agents/skills")


@dataclass(frozen=True)
class Enlace:
    ruta: Path  # donde va el enlace
    destino: str  # lo que guarda el enlace, tal cual (relativo o absoluto)

    def estado(self) -> str:
        if self.ruta.is_symlink():
            if os.readlink(self.ruta) == self.destino:
                return "ok" if self.ruta.exists() else "roto"
            return "conflicto"
        return "conflicto" if self.ruta.exists() else "falta"


def home() -> Path:
    return Path(os.environ.get("ENLACES_HOME") or Path.home())


def skills(raiz: Path) -> list[str]:
    return sorted(
        p.name for p in (raiz / "skills").iterdir() if p.is_dir() and (p / "SKILL.md").is_file()
    )


def esperados(raiz: Path, usuario: bool) -> list[Enlace]:
    enlaces = [Enlace(raiz / "CLAUDE.md", "AGENTS.md")]
    for carpeta in CARPETAS_DE_SKILLS:
        for skill in skills(raiz):
            enlaces.append(Enlace(raiz / carpeta / skill, f"../../skills/{skill}"))
    if usuario:
        for carpeta in CARPETAS_DE_SKILLS:
            for skill in skills(raiz):
                enlaces.append(Enlace(home() / carpeta / skill, str(raiz / "skills" / skill)))
    return enlaces


def sobrantes(raiz: Path) -> list[Path]:
    """Enlaces de las carpetas de skills del repositorio que ya no corresponden a un skill."""
    vigentes = set(skills(raiz))
    sobran = []
    for carpeta in CARPETAS_DE_SKILLS:
        for ruta in sorted((raiz / carpeta).glob("*")):
            if ruta.is_symlink() and ruta.name not in vigentes:
                sobran.append(ruta)
    return sobran


def main(argv: list[str] | None = None, raiz: Path = RAIZ) -> int:
    opciones = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    opciones.add_argument(
        "--usuario", action="store_true", help="también en ~/.claude/skills y ~/.agents/skills"
    )
    opciones.add_argument("--revisar", action="store_true", help="solo revisa; no cambia nada")
    opciones.add_argument("--limpiar", action="store_true", help="quita enlaces que sobran")
    args = opciones.parse_args(argv)

    pendiente = False
    for enlace in esperados(raiz, args.usuario):
        estado = enlace.estado()
        if estado == "falta" and not args.revisar:
            enlace.ruta.parent.mkdir(parents=True, exist_ok=True)
            enlace.ruta.symlink_to(enlace.destino)
            estado = "creado"
        pendiente |= estado in ("falta", "roto", "conflicto")
        if estado != "ok":
            print(f"{estado:9} {enlace.ruta} -> {enlace.destino}")
    for ruta in sobrantes(raiz):
        if args.limpiar and not args.revisar:
            ruta.unlink()
            print(f"{'quitado':9} {ruta}")
        else:
            pendiente = True
            print(f"{'sobra':9} {ruta} -> {os.readlink(ruta)}")
    if not pendiente:
        print("Enlaces en orden.")
    return 1 if pendiente else 0


if __name__ == "__main__":
    sys.exit(main())
