import json

import pytest
from fastapi.testclient import TestClient

from consulta.main import create_app


@pytest.fixture
def cliente(contenedor):
    # sse-starlette keeps a global event bound to the loop; it is reset between tests.
    try:
        from sse_starlette.sse import AppStatus

        AppStatus.should_exit_event = None
    except (ImportError, AttributeError):
        pass
    with TestClient(create_app(contenedor=contenedor)) as c:
        yield c


def _eventos_sse(texto: str) -> list[tuple[str, dict]]:
    eventos = []
    for bloque in texto.replace("\r\n", "\n").split("\n\n"):
        campos = dict(linea.split(": ", 1) for linea in bloque.splitlines() if ": " in linea)
        if "event" in campos:
            eventos.append((campos["event"], json.loads(campos.get("data", "{}"))))
    return eventos


def test_salud(cliente):
    assert cliente.get("/api/salud").json() == {"status": "ok", "modelo": "simulado"}


def test_datasets(cliente):
    datasets = cliente.get("/api/datasets").json()
    assert [d["nombre"] for d in datasets] == ["rrhh", "tienda"]
    assert datasets[1] == {
        "nombre": "tienda",
        "descripcion": "Tienda en línea: pedidos y sus totales",
        "n_tablas": 1,
    }


def test_esquema_de_un_dataset(cliente):
    esquema = cliente.get("/api/datasets/tienda/esquema").json()
    assert esquema["dataset"] == "tienda" and esquema["tablas"][0]["nombre"] == "pedido"


def test_esquema_de_dataset_inexistente_da_404(cliente):
    assert cliente.get("/api/datasets/pg_catalog/esquema").status_code == 404


def test_crear_conversacion_con_dataset(cliente):
    assert cliente.post("/api/conversaciones", json={"dataset": "rrhh"}).json()["dataset"] == "rrhh"
    assert cliente.post("/api/conversaciones", json={"dataset": "otro"}).status_code == 404


def test_conversaciones_y_pregunta_por_sse(cliente):
    conv = cliente.post("/api/conversaciones", json={"titulo": "Pruebas"}).json()
    assert conv["titulo"] == "Pruebas"

    r = cliente.post(f"/api/conversaciones/{conv['id']}/preguntas", json={"texto": "¿Cuántos?"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    eventos = _eventos_sse(r.text)
    tipos = [t for t, _ in eventos]
    assert tipos[-1] == "fin" and "resultado" in tipos
    assert dict(eventos)["dataset"]["dataset"] == "tienda"

    detalle = cliente.get(f"/api/conversaciones/{conv['id']}").json()
    assert detalle["dataset"] == "tienda"
    assert [m["rol"] for m in detalle["mensajes"]] == ["usuario", "asistente"]
    auditoria = cliente.get("/api/auditoria").json()[0]
    assert auditoria["estado"] == "ejecutada" and auditoria["dataset"] == "tienda"


def test_elegir_o_cambiar_el_dataset_a_mano(cliente):
    conv = cliente.post("/api/conversaciones").json()
    assert conv["dataset"] is None
    url = f"/api/conversaciones/{conv['id']}"

    r = cliente.patch(url, json={"dataset": "rrhh"})
    assert r.status_code == 200 and r.json()["dataset"] == "rrhh"
    assert cliente.get(url).json()["dataset"] == "rrhh"
    # It can be changed again; the next question no longer asks for or announces the dataset.
    assert cliente.patch(url, json={"dataset": "tienda"}).json()["dataset"] == "tienda"
    eventos = _eventos_sse(cliente.post(f"{url}/preguntas", json={"texto": "¿Cuántos?"}).text)
    tipos = [t for t, _ in eventos]
    assert "resultado" in tipos and "dataset" not in tipos and "aclaracion" not in tipos

    assert cliente.patch(url, json={"dataset": "pg_catalog"}).status_code == 404
    assert cliente.patch("/api/conversaciones/9999", json={"dataset": "rrhh"}).status_code == 404
    assert cliente.patch(url, json={"dataset": ""}).status_code == 422
    assert cliente.get(url).json()["dataset"] == "tienda"  # failed attempts do not change it


def test_el_sql_generado_no_sale_de_la_api(cliente, contenedor):
    conv = cliente.post("/api/conversaciones").json()
    url = f"/api/conversaciones/{conv['id']}/preguntas"
    ejecutada = cliente.post(url, json={"texto": "¿Cuántos?"}).text
    rechazada = cliente.post(url, json={"texto": "borra todo"}).text  # the model proposes a DELETE

    # No `sql` event or `sql` field in the stream, the messages or the audit log.
    for texto in (ejecutada, rechazada):
        assert "event: sql" not in texto and '"sql"' not in texto
        assert "FROM pedido" not in texto  # the generated SQL (SELECT … / DELETE FROM pedido)
    assert "rechazo" in [t for t, _ in _eventos_sse(rechazada)]
    mensajes = cliente.get(f"/api/conversaciones/{conv['id']}").json()["mensajes"]
    assert all("sql" not in m for m in mensajes)
    assert all("sql" not in a for a in cliente.get("/api/auditoria").json())

    # Internally the SQL still exists: it was executed and stored in the audit log.
    # (The version normalized by the validator is executed: COUNT in uppercase).
    assert contenedor.ejecutor.ejecutadas == ["SELECT COUNT(*) AS total_pedidos FROM pedido"]
    assert {a.sql for a in contenedor.auditoria.entradas} == {
        "SELECT COUNT(*) AS total_pedidos FROM pedido",
        "DELETE FROM pedido",
    }


def test_eliminar_conversacion(cliente):
    a = cliente.post("/api/conversaciones", json={"titulo": "Borrar"}).json()
    b = cliente.post("/api/conversaciones", json={"titulo": "Conservar"}).json()
    cliente.post(f"/api/conversaciones/{a['id']}/preguntas", json={"texto": "¿Cuántos?"})

    r = cliente.delete(f"/api/conversaciones/{a['id']}")
    assert r.status_code == 204 and r.content == b""
    assert cliente.get(f"/api/conversaciones/{a['id']}").status_code == 404
    assert [c["id"] for c in cliente.get("/api/conversaciones").json()] == [b["id"]]
    # The audit log of the deleted conversation is kept.
    assert cliente.get("/api/auditoria").json()[0]["pregunta"] == "¿Cuántos?"
    # Deleting it again (or one that never existed) returns 404.
    assert cliente.delete(f"/api/conversaciones/{a['id']}").status_code == 404
    # A new id does not reuse the deleted one's.
    assert cliente.post("/api/conversaciones").json()["id"] not in (a["id"], b["id"])


def test_pregunta_a_conversacion_inexistente_da_404(cliente):
    r = cliente.post("/api/conversaciones/999/preguntas", json={"texto": "hola"})
    assert r.status_code == 404


def test_pregunta_vacia_da_422(cliente):
    conv = cliente.post("/api/conversaciones").json()
    r = cliente.post(f"/api/conversaciones/{conv['id']}/preguntas", json={"texto": ""})
    assert r.status_code == 422
