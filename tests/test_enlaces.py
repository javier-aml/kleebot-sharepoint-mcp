import contextlib
import io
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import enlaces


@pytest.fixture
def raiz(tmp_path, monkeypatch):
    raiz = tmp_path / "repo"
    for skill in ("sharepoint-archivar", "otro"):
        (raiz / "skills" / skill).mkdir(parents=True)
        (raiz / "skills" / skill / "SKILL.md").write_text("---\nname: x\n---\n")
    (raiz / "skills" / "sin-skill-md").mkdir()
    (raiz / "AGENTS.md").write_text("reglas")
    monkeypatch.setenv("ENLACES_HOME", str(tmp_path / "home"))
    return raiz


def correr(raiz: Path, *argv: str) -> tuple[int, str]:
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        codigo = enlaces.main(list(argv), raiz=raiz)
    return codigo, salida.getvalue()


def test_crea_los_enlaces_del_repositorio(raiz, tmp_path):
    codigo, salida = correr(raiz)
    assert codigo == 0, salida
    assert os.readlink(raiz / "CLAUDE.md") == "AGENTS.md"
    assert (raiz / "CLAUDE.md").read_text() == "reglas"
    for carpeta in (".claude/skills", ".agents/skills"):
        assert os.readlink(raiz / carpeta / "otro") == "../../skills/otro"
        assert (raiz / carpeta / "sharepoint-archivar" / "SKILL.md").is_file()
        assert not (raiz / carpeta / "sin-skill-md").exists()
    assert not (tmp_path / "home").exists()
    assert correr(raiz, "--revisar") == (0, "Enlaces en orden.\n")


def test_revisar_no_cambia_nada_y_avisa(raiz):
    codigo, salida = correr(raiz, "--revisar")
    assert codigo == 1
    assert "falta" in salida
    assert not (raiz / "CLAUDE.md").is_symlink()


def test_usuario_enlaza_en_las_carpetas_del_usuario(raiz, tmp_path):
    assert correr(raiz, "--usuario")[0] == 0
    for carpeta in (".claude/skills", ".agents/skills"):
        enlace = tmp_path / "home" / carpeta / "sharepoint-archivar"
        assert enlace.resolve() == (raiz / "skills" / "sharepoint-archivar").resolve()


def test_no_reemplaza_lo_que_no_es_suyo(raiz):
    (raiz / "CLAUDE.md").write_text("propio")
    codigo, salida = correr(raiz)
    assert codigo == 1
    assert "conflicto" in salida
    assert (raiz / "CLAUDE.md").read_text() == "propio"


def test_limpiar_quita_enlaces_de_skills_que_ya_no_existen(raiz):
    correr(raiz)
    viejo = raiz / ".claude/skills/skill-viejo"
    viejo.symlink_to("../../skills/skill-viejo")
    codigo, salida = correr(raiz)
    assert codigo == 1
    assert "sobra" in salida
    assert correr(raiz, "--limpiar")[0] == 0
    assert not viejo.is_symlink()
