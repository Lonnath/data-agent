import pytest
from conftest import DATASETS

from consulta.adaptadores.salida.memoria import EjecutorFijo, LectorEsquemaFijo
from consulta.aplicacion.eventos import TipoEvento
from consulta.dominio.errores import ConversacionNoEncontrada, DatasetNoEncontrado
from consulta.dominio.modelos import EstadoAuditoria, Rol


async def _eventos(contenedor, pregunta, conversacion_id=None):
    if conversacion_id is None:
        conversacion_id = (await contenedor.gestionar_conversaciones().crear()).id
    return [e async for e in contenedor.preguntar().ejecutar(conversacion_id, pregunta)]


def _tipos(eventos):
    return [e.tipo for e in eventos if e.tipo is not TipoEvento.ESTADO]


async def test_flujo_completo(contenedor):
    eventos = await _eventos(contenedor, "¿Cuántos pedidos hay?")
    assert _tipos(eventos) == [
        TipoEvento.DATASET,
        TipoEvento.SQL,
        TipoEvento.RESULTADO,
        *[TipoEvento.TEXTO] * 5,
        TipoEvento.SUGERENCIAS,
        TipoEvento.FIN,
    ]
    assert eventos_de(eventos, TipoEvento.DATASET)["dataset"] == "tienda"
    resultado = eventos_de(eventos, TipoEvento.RESULTADO)
    assert resultado["filas"] == [[3]] and resultado["visualizacion"] == "numero"

    conv = await contenedor.conversaciones.obtener(1)
    assert conv.dataset == "tienda"
    assert [m.rol for m in conv.mensajes] == [Rol.USUARIO, Rol.ASISTENTE]
    assert conv.mensajes[1].contenido.strip() == "Hay 3 pedidos en total."
    entrada = contenedor.auditoria.entradas[0]
    assert entrada.estado is EstadoAuditoria.EJECUTADA and entrada.dataset == "tienda"
    assert contenedor.ejecutor.datasets == ["tienda"]


def eventos_de(eventos, tipo):
    return next(e for e in eventos if e.tipo is tipo).datos


# --- Dataset choice -----------------------------------------------------------------------


async def test_el_agente_deduce_el_dataset(contenedor):
    await _eventos(contenedor, "¿Cuántos empleados hay?")
    conv = await contenedor.conversaciones.obtener(1)
    assert conv.dataset == "rrhh"
    assert contenedor.ejecutor.ejecutadas == ["SELECT COUNT(*) AS n FROM empleado"]
    assert contenedor.ejecutor.datasets == ["rrhh"]


async def test_en_el_seguimiento_no_se_vuelve_a_elegir(contenedor):
    conv = await contenedor.gestionar_conversaciones().crear()
    primera = await _eventos(contenedor, "¿Cuántos pedidos hay?", conv.id)
    segunda = await _eventos(contenedor, "¿Y por mes?", conv.id)
    assert contenedor.modelo.elecciones == ["¿Cuántos pedidos hay?"]
    assert TipoEvento.DATASET in _tipos(primera) and TipoEvento.DATASET not in _tipos(segunda)
    conv = await contenedor.conversaciones.obtener(conv.id)
    assert len(conv.mensajes) == 4


async def test_pregunta_sin_pistas_pide_aclarar_el_dataset(contenedor):
    conv = await contenedor.gestionar_conversaciones().crear()
    eventos = await _eventos(contenedor, "¿Cuántos registros hay?", conv.id)
    assert _tipos(eventos) == [TipoEvento.ACLARACION, TipoEvento.FIN]
    assert eventos_de(eventos, TipoEvento.ACLARACION)["mensaje"] == (
        "¿De la tienda o de recursos humanos?"
    )
    assert contenedor.ejecutor.ejecutadas == []
    assert contenedor.auditoria.entradas[0].motivo == "dataset_ambiguo"
    assert (await contenedor.conversaciones.obtener(conv.id)).dataset is None

    # The user clarifies in the next message and the choice is made again with that history.
    await _eventos(contenedor, "De recursos humanos", conv.id)
    assert (await contenedor.conversaciones.obtener(conv.id)).dataset == "rrhh"


async def test_dataset_inventado_por_el_modelo_se_trata_como_duda(contenedor):
    eventos = await _eventos(contenedor, "Un dataset inventado")
    assert _tipos(eventos) == [TipoEvento.ACLARACION, TipoEvento.FIN]
    mensaje = eventos_de(eventos, TipoEvento.ACLARACION)["mensaje"]
    assert "rrhh" in mensaje and "tienda" in mensaje  # the real options are offered


async def test_con_un_solo_dataset_no_se_consulta_al_modelo(contenedor):
    contenedor.lector_esquema = LectorEsquemaFijo({"tienda": DATASETS["tienda"]})
    await _eventos(contenedor, "¿Cuántos pedidos hay?")
    assert contenedor.modelo.elecciones == []
    assert contenedor.ejecutor.datasets == ["tienda"]


async def test_conversacion_con_dataset_fijo(contenedor):
    conv = await contenedor.gestionar_conversaciones().crear(dataset="tienda")
    await _eventos(contenedor, "¿Cuántos pedidos hay?", conv.id)
    assert contenedor.modelo.elecciones == []


async def test_crear_conversacion_con_dataset_inexistente(contenedor):
    with pytest.raises(DatasetNoEncontrado):
        await contenedor.gestionar_conversaciones().crear(dataset="no_existe")


async def test_sql_de_otro_dataset_se_bloquea(contenedor):
    conv = await contenedor.gestionar_conversaciones().crear(dataset="rrhh")
    eventos = await _eventos(contenedor, "Cruza con los pedidos", conv.id)
    assert _tipos(eventos) == [TipoEvento.RECHAZO, TipoEvento.FIN]
    assert "no pertenece" in eventos_de(eventos, TipoEvento.RECHAZO)["mensaje"]
    assert contenedor.ejecutor.ejecutadas == []


# --- Pre-existing cases --------------------------------------------------------------------


async def test_pregunta_ambigua_pide_aclaracion_sin_ejecutar(contenedor):
    eventos = await _eventos(contenedor, "¿Quién es el mejor cliente?")
    assert _tipos(eventos) == [TipoEvento.DATASET, TipoEvento.ACLARACION, TipoEvento.FIN]
    assert contenedor.ejecutor.ejecutadas == []


async def test_saludo_sin_dataset_se_responde_como_conversacion(contenedor):
    conv = await contenedor.gestionar_conversaciones().crear()
    eventos = await _eventos(contenedor, "hola", conv.id)
    # Plain text (not a clarification notice) and the conversation stays without a dataset.
    assert _tipos(eventos) == [TipoEvento.TEXTO, TipoEvento.FIN]
    assert eventos[-2].datos["fragmento"] == "¡Hola! ¿De qué tema hablamos?"
    guardada = await contenedor.gestionar_conversaciones().obtener(conv.id)
    assert guardada.dataset is None
    assert guardada.mensajes[-1].contenido == "¡Hola! ¿De qué tema hablamos?"
    entrada = contenedor.auditoria.entradas[-1]
    assert entrada.estado is EstadoAuditoria.SIN_SQL and entrada.motivo == "conversacion"


async def test_charla_con_dataset_responde_en_texto_sin_ejecutar(contenedor):
    conv = await contenedor.gestionar_conversaciones().crear(dataset="tienda")
    eventos = await _eventos(contenedor, "¡gracias!", conv.id)
    assert _tipos(eventos) == [TipoEvento.TEXTO, TipoEvento.SUGERENCIAS, TipoEvento.FIN]
    assert eventos_de(eventos, TipoEvento.TEXTO)["fragmento"] == "¡Con gusto!"
    assert contenedor.ejecutor.ejecutadas == []
    assert contenedor.auditoria.entradas[-1].motivo == "conversacion"


async def test_fuera_de_alcance(contenedor):
    eventos = await _eventos(contenedor, "¿Qué clima hace hoy?")
    assert _tipos(eventos) == [TipoEvento.DATASET, TipoEvento.FUERA_DE_ALCANCE, TipoEvento.FIN]


async def test_sql_peligroso_se_bloquea_aunque_el_modelo_lo_proponga(contenedor):
    eventos = await _eventos(contenedor, "Borra todos los pedidos")
    assert _tipos(eventos) == [TipoEvento.DATASET, TipoEvento.RECHAZO, TipoEvento.FIN]
    assert contenedor.ejecutor.ejecutadas == []
    entrada = contenedor.auditoria.entradas[0]
    assert entrada.estado is EstadoAuditoria.RECHAZADA and entrada.sql == "DELETE FROM pedido"


async def test_error_de_base_de_datos_se_informa(contenedor):
    contenedor.ejecutor = EjecutorFijo(error="relation does not exist")
    eventos = await _eventos(contenedor, "¿Cuántos pedidos hay?")
    assert _tipos(eventos) == [TipoEvento.DATASET, TipoEvento.SQL, TipoEvento.ERROR, TipoEvento.FIN]
    assert contenedor.auditoria.entradas[0].estado is EstadoAuditoria.ERROR


async def test_conversacion_inexistente(contenedor):
    with pytest.raises(ConversacionNoEncontrada):
        await _eventos(contenedor, "hola", conversacion_id=999)
