import pytest

from sharepoint_mcp import naming
from sharepoint_mcp.errors import SharePointError


@pytest.mark.parametrize("ruta", ["../x", "a//b", "a/./b", "a\\b"])
def test_partes_rechaza_rutas_que_escapan(ruta):
    with pytest.raises(SharePointError):
        naming.partes(ruta)


def test_partes_normaliza_barras():
    assert naming.partes("/ACME/2026-x/") == ["ACME", "2026-x"]
    assert naming.partes("") == []


def test_validar_aplica_niveles_y_patron_de_archivo(config):
    conv = config.convencion
    ok = ["ACME", "2026-portal", "Minutas", "2026-12-10_kickoff_v1.pdf"]
    assert naming.validar(conv, ok, es_archivo=True) == []
    malo = ["acme", "portal", "Otros", "Kick Off.exe"]
    problemas = naming.validar(conv, malo, es_archivo=True)
    assert len(problemas) == 5  # cliente, proyecto, categoría, extensión, patrón


def test_archivo_fuera_de_la_estructura(config):
    problemas = naming.validar(config.convencion, ["ACME", "2026-12-10_x.pdf"], es_archivo=True)
    assert any("debe ir dentro de" in p for p in problemas)


def test_reglas_de_sharepoint():
    assert naming.problemas_sharepoint("a:b") and naming.problemas_sharepoint("CON.txt")
    assert naming.problemas_sharepoint("x.") and not naming.problemas_sharepoint("ok.pdf")


def test_sugerir_limpia_sin_inventar():
    assert naming.sugerir("Minuta Reunión #3.PDF") == "Minuta-Reunion-3.pdf"
