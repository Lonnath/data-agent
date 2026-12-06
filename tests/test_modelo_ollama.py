"""Ollama adapter with a simulated server (httpx.MockTransport): no network, GPU or Ollama.

It checks what the adapter SENDS (model, structured output, history, that the SQL does not
reach the explanation) and how it INTERPRETS the responses (JSON, streamed NDJSON, errors).
"""

import json

import httpx
import pytest

from consulta.adaptadores.salida.ollama import ModeloOllama
from consulta.dominio.errores import ModeloNoDisponible
from consulta.dominio.modelos import (
    Columna,
    Dataset,
    Esquema,
    Mensaje,
    ResultadoConsulta,
    Rol,
    Tabla,
    TipoPropuesta,
)

ESQUEMA = Esquema(
    (Tabla("pedido", (Columna("id", "integer", False), Columna("total", "numeric", True))),)
)
DATASETS = [Dataset("tienda", "Pedidos"), Dataset("rrhh", "Empleados")]


def _modelo(responder) -> tuple[ModeloOllama, list[dict]]:
    """Model connected to a fake Ollama; `responder(cuerpo)` returns the response."""
    enviados: list[dict] = []

    def manejar(peticion: httpx.Request) -> httpx.Response:
        cuerpo = json.loads(peticion.content)
        enviados.append(cuerpo)
        return responder(cuerpo)

    cliente = httpx.AsyncClient(base_url="http://ollama", transport=httpx.MockTransport(manejar))
    return ModeloOllama("http://ollama", "modelo-prueba", cliente), enviados


def _json(contenido: dict) -> httpx.Response:
    return httpx.Response(
        200, json={"message": {"role": "assistant", "content": json.dumps(contenido)}}
    )


async def test_propone_sql_con_salida_estructurada_e_historial():
    m, enviados = _modelo(
        lambda _: _json(
            {
                "tipo": "consulta",
                "sql": "SELECT COUNT(*) FROM pedido;",
                "sugerencias": ["a", " ", "b", "c", "d"],
            }
        )
    )
    historial = [Mensaje(Rol.USUARIO, "hola"), Mensaje(Rol.ASISTENTE, "Total: 5", sql="SELECT 5")]
    p = await m.proponer_sql("¿Cuántos pedidos?", ESQUEMA, historial)

    assert p.tipo is TipoPropuesta.CONSULTA
    assert p.sql == "SELECT COUNT(*) FROM pedido"  # without the trailing ;
    assert p.sugerencias == ("a", "b", "c")  # empty ones removed, 3 at most
    cuerpo = enviados[0]
    assert cuerpo["model"] == "modelo-prueba" and cuerpo["stream"] is False
    assert cuerpo["format"]["properties"]["tipo"]["enum"] == [
        "consulta",
        "conversacion",
        "aclaracion",
        "fuera_de_alcance",
    ]
    roles = [x["role"] for x in cuerpo["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert "pedido" in cuerpo["messages"][0]["content"]  # the schema goes in the instructions
    assert "[SQL usado: SELECT 5]" in cuerpo["messages"][2]["content"]  # for follow-ups


async def test_consulta_sin_sql_se_convierte_en_aclaracion():
    m, _ = _modelo(lambda _: _json({"tipo": "consulta", "sql": "", "mensaje": "¿Qué periodo?"}))
    p = await m.proponer_sql("ventas", ESQUEMA, [])
    assert p.tipo is TipoPropuesta.ACLARACION and p.sql is None and p.mensaje == "¿Qué periodo?"


async def test_saludo_responde_con_mensaje_natural():
    m, _ = _modelo(
        lambda _: _json(
            {"tipo": "aclaracion", "mensaje": "¡Hola! Puedo contarte sobre tus pedidos."}
        )
    )
    p = await m.proponer_sql("hola", ESQUEMA, [])
    assert p.tipo is TipoPropuesta.ACLARACION and p.mensaje.startswith("¡Hola!")


@pytest.mark.parametrize(
    ("respuesta", "esperado", "aclaracion"),
    [
        ({"dataset": " Tienda "}, "tienda", None),
        ({"dataset": "inventado", "aclaracion": "¿Cuál?"}, None, "¿Cuál?"),
        ({"dataset": None, "aclaracion": "  "}, None, None),
    ],
)
async def test_elegir_dataset(respuesta, esperado, aclaracion):
    m, enviados = _modelo(lambda _: _json(respuesta))
    s = await m.elegir_dataset("¿Cuántos pedidos?", DATASETS, [])
    assert s.dataset == esperado and s.aclaracion == aclaracion
    assert "- tienda: Pedidos" in enviados[0]["messages"][0]["content"]


async def test_charla_en_ambas_fases():
    m, enviados = _modelo(
        lambda _: _json({"tipo": "conversacion", "mensaje": "¡De nada!", "sugerencias": ["x"]})
    )
    p = await m.proponer_sql("gracias", ESQUEMA, [])
    assert p.tipo is TipoPropuesta.CONVERSACION and p.mensaje == "¡De nada!" and p.sql is None
    assert "conversacion" in enviados[0]["format"]["properties"]["tipo"]["enum"]

    m, _ = _modelo(lambda _: _json({"charla": True, "aclaracion": "¡Hola! ¿Música o películas?"}))
    s = await m.elegir_dataset("hola", DATASETS, [])
    assert s.charla and s.dataset is None and s.aclaracion == "¡Hola! ¿Música o películas?"


async def test_charla_sin_respuesta_del_modelo_usa_el_respaldo_en_texto_libre():
    def responder(cuerpo):
        if "format" in cuerpo:  # 1ª llamada (estructurada): no marca charla ni da texto
            return _json({"charla": False, "dataset": None, "aclaracion": None})
        return httpx.Response(200, json={"message": {"content": " ¡A ti! ¿Seguimos? "}})

    m, enviados = _modelo(responder)
    s = await m.elegir_dataset("gracias!", DATASETS, [])
    assert s.charla and s.aclaracion == "¡A ti! ¿Seguimos?"
    assert "format" not in enviados[1] and "Pedidos" in enviados[1]["messages"][0]["content"]

    # A data question without an answer does NOT trigger the fallback: it is still "I don't know".
    m, enviados = _modelo(lambda _: _json({"dataset": None}))
    s = await m.elegir_dataset("¿Cuántos clientes hay?", DATASETS, [])
    assert not s.charla and s.aclaracion is None and len(enviados) == 1


async def test_explicar_en_streaming_sin_enviar_el_sql():
    lineas = [
        {"message": {"content": "Hay "}},
        {"message": {"content": "**3** pedidos."}},
        {"done": True},
    ]
    m, enviados = _modelo(
        lambda _: httpx.Response(200, content="\n".join(json.dumps(x) for x in lineas).encode())
    )
    r = ResultadoConsulta(("total",), ("int8",), ((3,),), False, 1.0)
    fragmentos = [
        f async for f in m.explicar("¿Cuántos?", "SELECT COUNT(*) FROM pedido_secreto", r, [])
    ]

    assert "".join(fragmentos) == "Hay **3** pedidos."
    cuerpo = enviados[0]
    assert cuerpo["stream"] is True
    assert "pedido_secreto" not in json.dumps(cuerpo)  # the SQL never reaches the model
    assert "total" in cuerpo["messages"][1]["content"]


async def test_formato_invalido_da_modelo_no_disponible():
    m, _ = _modelo(lambda _: httpx.Response(200, json={"message": {"content": "esto no es JSON"}}))
    with pytest.raises(ModeloNoDisponible, match="formato inválido"):
        await m.proponer_sql("x", ESQUEMA, [])


async def test_error_http_de_ollama():
    m, _ = _modelo(lambda _: httpx.Response(404, text='{"error":"model not found"}'))
    with pytest.raises(ModeloNoDisponible, match="model not found"):
        await m.elegir_dataset("x", DATASETS, [])


async def test_sin_conexion_con_ollama():
    def caido(_):
        raise httpx.ConnectError("rechazada")

    m, _ = _modelo(caido)
    with pytest.raises(ModeloNoDisponible, match="ollama serve"):
        await m.proponer_sql("x", ESQUEMA, [])
    with pytest.raises(ModeloNoDisponible, match="ollama serve"):
        _ = [
            f
            async for f in m.explicar("x", "SELECT 1", ResultadoConsulta((), (), (), False, 0), [])
        ]
