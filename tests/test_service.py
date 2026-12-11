import httpx
import pytest

from sharepoint_mcp import service as service_module
from sharepoint_mcp.errors import SharePointError
from sharepoint_mcp.graph import CHUNK_UNIT, GraphClient
from sharepoint_mcp.service import DocumentService

pytestmark = pytest.mark.anyio

DEST = "ACME/2026-portal/Minutas"


async def _no_sleep(_):
    return None


@pytest.fixture
async def svc(fake, config):
    graph = GraphClient(
        lambda: "token", transport=httpx.MockTransport(fake.handler), sleep=_no_sleep
    )
    service = DocumentService(graph, config)
    yield service
    await service.close()
    await graph.close()


async def _esperar(svc, trabajo_id):
    for _ in range(200):
        estado = svc.estado_trabajo(trabajo_id)
        if estado["estado"] != "en_curso":
            return estado
        await __import__("asyncio").sleep(0.01)
    raise AssertionError("el trabajo no terminó")


async def test_explorar_relativo_a_la_raiz(svc, fake):
    fake.put_file(f"Clientes/{DEST}/2026-12-10_kickoff.pdf", b"hola")
    fake.put_file("Otros/secreto.pdf", b"x")
    resultado = await svc.explorar("ACME", profundidad=3)
    rutas = [e["ruta"] for e in resultado["elementos"]]
    assert f"{DEST}/2026-12-10_kickoff.pdf" in rutas
    assert not any("secreto" in r for r in rutas)


async def test_planear_y_aplicar_crea_carpetas_y_verifica_hash(svc, fake, origen):
    (origen / "2026-12-10_kickoff.pdf").write_bytes(b"a" * 1000)
    (origen / "Anexos").mkdir()
    (origen / "Anexos" / "2026-12-10_fotos.pdf").write_bytes(b"b" * 10)
    (origen / ".oculto").write_text("no")
    plan = await svc.planear_subida(str(origen), DEST)
    assert plan["aplicable"] and plan["nuevos"] == 2 and plan["total"] == 2
    trabajo = await _esperar(svc, svc.aplicar_plan(plan["plan_id"])["trabajo_id"])
    assert trabajo["estado"] == "completo", trabajo
    assert fake.resolve(f"Clientes/{DEST}/Anexos/2026-12-10_fotos.pdf")["content"] == b"b" * 10
    with pytest.raises(SharePointError, match="plan_desconocido"):
        svc.aplicar_plan(plan["plan_id"])


async def test_plan_con_nombres_invalidos_no_se_aplica(svc, origen):
    (origen / "Minuta Reunión.PDF").write_bytes(b"x")
    plan = await svc.planear_subida(str(origen), DEST)
    assert plan["invalidos"] == 1 and not plan["aplicable"]
    with pytest.raises(SharePointError, match="plan_no_aplicable"):
        svc.aplicar_plan(plan["plan_id"])


async def test_existente_falla_o_crea_nueva_version(svc, fake, origen):
    fake.put_file(f"Clientes/{DEST}/2026-12-10_kickoff.pdf", b"viejo")
    (origen / "2026-12-10_kickoff.pdf").write_bytes(b"nuevo")
    plan = await svc.planear_subida(str(origen / "2026-12-10_kickoff.pdf"), DEST)
    assert plan["existentes"] == 1 and not plan["aplicable"]
    plan = await svc.planear_subida(str(origen / "2026-12-10_kickoff.pdf"), DEST, "nueva_version")
    trabajo = await _esperar(svc, svc.aplicar_plan(plan["plan_id"])["trabajo_id"])
    assert trabajo["hechos"][0]["accion"] == "nueva_version"
    versiones = await svc.versiones(f"{DEST}/2026-12-10_kickoff.pdf")
    assert len(versiones["versiones"]) == 2


async def test_subida_grande_por_sesion_sin_token(svc, fake, origen, monkeypatch):
    monkeypatch.setattr(service_module, "SIMPLE_MAX", 100)
    monkeypatch.setattr(service_module, "CHUNK", CHUNK_UNIT)
    data = bytes(range(256)) * 3000  # ~750 KiB: 3 bloques
    (origen / "2026-12-10_video.bin").write_bytes(data)
    plan = await svc.planear_subida(str(origen), DEST)
    trabajo = await _esperar(svc, svc.aplicar_plan(plan["plan_id"])["trabajo_id"])
    assert trabajo["estado"] == "completo", trabajo
    assert fake.resolve(f"Clientes/{DEST}/2026-12-10_video.bin")["content"] == data


async def test_origen_fuera_de_la_allowlist(svc, tmp_path):
    otro = tmp_path / "otro.pdf"
    otro.write_bytes(b"x")
    with pytest.raises(SharePointError, match="origen_no_permitido"):
        await svc.planear_subida(str(otro), DEST)


async def test_symlink_que_escapa_no_se_sube(svc, origen, tmp_path):
    secreto = tmp_path / "secreto.pdf"
    secreto.write_bytes(b"x")
    (origen / "2026-12-10_enlace.pdf").symlink_to(secreto)
    with pytest.raises(SharePointError, match="origen_no_permitido"):
        await svc.planear_subida(str(origen / "2026-12-10_enlace.pdf"), DEST)
    plan = await svc.planear_subida(str(origen), DEST)
    assert plan["total"] == 0 and not plan["aplicable"]


async def test_mover_valida_destino_y_no_reemplaza(svc, fake):
    fake.put_file(f"Clientes/{DEST}/2026-12-10_a.pdf", b"a")
    fake.put_file(f"Clientes/{DEST}/2026-12-10_b.pdf", b"b")
    with pytest.raises(SharePointError, match="nombre_invalido"):
        await svc.mover(f"{DEST}/2026-12-10_a.pdf", f"{DEST}/mal nombre.pdf")
    with pytest.raises(SharePointError, match="ya_existe"):
        await svc.mover(f"{DEST}/2026-12-10_a.pdf", f"{DEST}/2026-12-10_b.pdf")
    movido = await svc.mover(f"{DEST}/2026-12-10_a.pdf", f"{DEST}/2026-12-10_c.pdf")
    assert movido["ruta"] == f"{DEST}/2026-12-10_c.pdf"


async def test_crear_carpeta_idempotente_y_validada(svc, fake):
    await svc.crear_carpeta("ACME/2026-portal/Entregables")
    await svc.crear_carpeta("ACME/2026-portal/Entregables")
    assert fake.resolve("Clientes/ACME/2026-portal/Entregables")
    with pytest.raises(SharePointError, match="nombre_invalido"):
        await svc.crear_carpeta("acme")


async def test_eliminar_solo_vacias_y_si_esta_permitido(svc, fake, config):
    fake.put_file(f"Clientes/{DEST}/2026-12-10_a.pdf", b"a")
    with pytest.raises(SharePointError, match="carpeta_no_vacia"):
        await svc.eliminar(DEST)
    await svc.eliminar(f"{DEST}/2026-12-10_a.pdf")
    assert fake.resolve(f"Clientes/{DEST}/2026-12-10_a.pdf") is None
    svc._config = config.model_copy(update={"permitir_eliminar": False})
    with pytest.raises(SharePointError, match="eliminar_desactivado"):
        await svc.eliminar(DEST)


async def test_restaurar_version(svc, fake):
    item = fake.put_file(f"Clientes/{DEST}/2026-12-10_a.pdf", b"v1")
    fake.versions[item["id"]].append(b"v2")
    item["content"] = b"v2"
    await svc.restaurar_version(f"{DEST}/2026-12-10_a.pdf", "1.0")
    assert item["content"] == b"v1" and len(fake.versions[item["id"]]) == 3
