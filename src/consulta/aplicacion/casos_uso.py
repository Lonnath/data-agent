"""Use cases (inbound ports). They orchestrate the domain through the outbound ports."""

from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from ..dominio.errores import (
    ConsultaRechazada,
    ConversacionNoEncontrada,
    DatasetNoEncontrado,
    ErrorEjecucion,
)
from ..dominio.modelos import (
    Conversacion,
    Dataset,
    EntradaAuditoria,
    Esquema,
    EstadoAuditoria,
    Mensaje,
    ResultadoConsulta,
    Rol,
    TipoPropuesta,
)
from ..dominio.validacion_sql import validar_sql
from ..dominio.visualizacion import sugerir_visualizacion
from ..puertos import (
    EjecutorConsultas,
    LectorEsquema,
    ModeloLenguaje,
    RegistroAuditoria,
    RepositorioConversaciones,
)
from .eventos import Evento, TipoEvento

MAX_HISTORIAL = 20  # previous messages sent to the model


@dataclass(frozen=True)
class Limites:
    filas: int = 500
    timeout_ms: int = 5000


def _serializable(valor: Any) -> Any:
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, (int, float, str, bool)) or valor is None:
        return valor
    return str(valor)


def resultado_a_dict(r: ResultadoConsulta) -> dict[str, Any]:
    return {
        "columnas": list(r.columnas),
        "tipos": list(r.tipos),
        "filas": [[_serializable(v) for v in fila] for fila in r.filas],
        "truncado": r.truncado,
        "duracion_ms": round(r.duracion_ms, 1),
        "visualizacion": sugerir_visualizacion(r).value,
    }


def _pedir_dataset(datasets: list[Dataset]) -> str:
    opciones = "; ".join(f"{d.nombre} ({(d.descripcion or '').split(':')[0]})" for d in datasets)
    return f"¿Sobre qué conjunto de datos es tu pregunta? Opciones: {opciones}."


class GestionarConversaciones:
    def __init__(self, repo: RepositorioConversaciones, lector: LectorEsquema) -> None:
        self._repo = repo
        self._lector = lector

    async def crear(self, titulo: str | None = None, dataset: str | None = None) -> Conversacion:
        """`dataset` is optional: if not given, the agent infers it from the first question."""
        if dataset is not None:
            await self._lector.leer(dataset)  # raises DatasetNoEncontrado if it does not exist
        return await self._repo.crear((titulo or "Nueva conversación").strip()[:200], dataset)

    async def obtener(self, conversacion_id: int) -> Conversacion:
        conv = await self._repo.obtener(conversacion_id)
        if conv is None:
            raise ConversacionNoEncontrada(conversacion_id)
        return conv

    async def listar(self, limite: int = 50) -> list[Conversacion]:
        return await self._repo.listar(limite)

    async def cambiar_dataset(self, conversacion_id: int, dataset: str) -> Conversacion:
        """Manual dataset choice: used by the UI when the agent could not infer it or
        when the user wants to query another one. The following questions use the new one."""
        conv = await self.obtener(conversacion_id)  # ConversacionNoEncontrada → 404
        await self._lector.leer(dataset)  # DatasetNoEncontrado → 404
        await self._repo.fijar_dataset(conversacion_id, dataset)
        return replace(conv, dataset=dataset)

    async def eliminar(self, conversacion_id: int) -> None:
        """Deletes the conversation and its messages; its audit log is kept."""
        if not await self._repo.eliminar(conversacion_id):
            raise ConversacionNoEncontrada(conversacion_id)


class ExplorarEsquema:
    def __init__(self, lector: LectorEsquema) -> None:
        self._lector = lector

    async def datasets(self) -> list[Dataset]:
        return await self._lector.listar_datasets()

    async def ejecutar(self, dataset: str) -> Esquema:
        return await self._lector.leer(dataset)


class ConsultarAuditoria:
    def __init__(self, auditoria: RegistroAuditoria) -> None:
        self._auditoria = auditoria

    async def ejecutar(self, limite: int = 50) -> list[EntradaAuditoria]:
        return await self._auditoria.recientes(limite)


class Preguntar:
    """Natural-language question → validated SQL → execution → streamed explanation."""

    def __init__(
        self,
        modelo: ModeloLenguaje,
        lector: LectorEsquema,
        ejecutor: EjecutorConsultas,
        conversaciones: RepositorioConversaciones,
        auditoria: RegistroAuditoria,
        limites: Limites,
    ) -> None:
        self._modelo = modelo
        self._lector = lector
        self._ejecutor = ejecutor
        self._conversaciones = conversaciones
        self._auditoria = auditoria
        self._limites = limites

    async def ejecutar(self, conversacion_id: int, pregunta: str) -> AsyncIterator[Evento]:
        conv = await self._conversaciones.obtener(conversacion_id)
        if conv is None:
            raise ConversacionNoEncontrada(conversacion_id)

        historial = conv.mensajes[-MAX_HISTORIAL:]
        await self._conversaciones.agregar_mensaje(conversacion_id, Mensaje(Rol.USUARIO, pregunta))

        dataset: str | None = None

        async def auditar(estado: EstadoAuditoria, **kw: Any) -> None:
            await self._auditoria.registrar(
                EntradaAuditoria(
                    pregunta, estado, conversacion_id=conversacion_id, dataset=dataset, **kw
                )
            )

        async def responder(texto: str, sql: str | None = None) -> None:
            await self._conversaciones.agregar_mensaje(
                conversacion_id, Mensaje(Rol.ASISTENTE, texto, sql=sql)
            )

        # 1. Dataset: the conversation's or, on the first question, the one the model infers.
        datasets = await self._lector.listar_datasets()
        if not datasets:
            raise ErrorEjecucion("No hay conjuntos de datos disponibles para consultar")
        por_nombre = {d.nombre: d for d in datasets}

        dataset = conv.dataset if conv.dataset in por_nombre else None
        if dataset is None:
            if len(datasets) == 1:
                dataset = datasets[0].nombre
            else:
                yield Evento(TipoEvento.ESTADO, {"mensaje": "Identificando el conjunto de datos"})
                seleccion = await self._modelo.elegir_dataset(pregunta, datasets, historial)
                if seleccion.charla and seleccion.aclaracion:
                    # Greeting or small talk before choosing a topic: answered as conversation.
                    # The conversation remains without a dataset (the UI offers to pick one).
                    await auditar(EstadoAuditoria.SIN_SQL, motivo="conversacion")
                    await responder(seleccion.aclaracion)
                    yield Evento(TipoEvento.TEXTO, {"fragmento": seleccion.aclaracion})
                    yield Evento(TipoEvento.FIN)
                    return
                if seleccion.dataset not in por_nombre:
                    # When in doubt, ask; never guess. The user's answer arrives
                    # as the next question and the choice is repeated with that history.
                    mensaje = seleccion.aclaracion or _pedir_dataset(datasets)
                    await auditar(EstadoAuditoria.SIN_SQL, motivo="dataset_ambiguo")
                    await responder(mensaje)
                    yield Evento(TipoEvento.ACLARACION, {"mensaje": mensaje})
                    yield Evento(TipoEvento.FIN)
                    return
                dataset = seleccion.dataset
            await self._conversaciones.fijar_dataset(conversacion_id, dataset)
            elegido = por_nombre[dataset]
            yield Evento(
                TipoEvento.DATASET,
                {"dataset": elegido.nombre, "descripcion": elegido.descripcion},
            )

        # 2. Dataset schema → SQL proposed by the model.
        yield Evento(TipoEvento.ESTADO, {"mensaje": "Leyendo el esquema"})
        try:
            esquema = await self._lector.leer(dataset)
        except DatasetNoEncontrado as e:  # deleted between listing and reading
            raise ErrorEjecucion(f"El conjunto de datos {e} ya no está disponible") from e

        yield Evento(TipoEvento.ESTADO, {"mensaje": "Generando la consulta"})
        propuesta = await self._modelo.proponer_sql(pregunta, esquema, historial)

        if propuesta.tipo is TipoPropuesta.CONVERSACION and propuesta.mensaje:
            # Greeting, thanks or small talk: plain text answer, not a notice.
            await auditar(EstadoAuditoria.SIN_SQL, motivo="conversacion")
            await responder(propuesta.mensaje)
            yield Evento(TipoEvento.TEXTO, {"fragmento": propuesta.mensaje})
            if propuesta.sugerencias:
                yield Evento(TipoEvento.SUGERENCIAS, {"preguntas": list(propuesta.sugerencias)})
            yield Evento(TipoEvento.FIN)
            return

        if propuesta.tipo is not TipoPropuesta.CONSULTA:
            tipo = (
                TipoEvento.ACLARACION
                if propuesta.tipo is TipoPropuesta.ACLARACION
                else TipoEvento.FUERA_DE_ALCANCE
            )
            mensaje = propuesta.mensaje or "No puedo responder eso con los datos disponibles."
            await auditar(EstadoAuditoria.SIN_SQL, motivo=propuesta.tipo.value)
            await responder(mensaje)
            yield Evento(tipo, {"mensaje": mensaje})
            yield Evento(TipoEvento.FIN)
            return

        # 3. Validation: read-only and only tables from this dataset.
        try:
            sql = validar_sql(propuesta.sql or "", esquema.nombres_tablas(), dataset)
        except ConsultaRechazada as e:
            await auditar(EstadoAuditoria.RECHAZADA, sql=propuesta.sql, motivo=str(e))
            mensaje = f"No ejecuté la consulta por seguridad: {e}. Solo puedo leer datos."
            await responder(mensaje, sql=propuesta.sql)
            yield Evento(TipoEvento.RECHAZO, {"mensaje": mensaje, "sql": propuesta.sql})
            yield Evento(TipoEvento.FIN)
            return

        yield Evento(TipoEvento.SQL, {"sql": sql})
        yield Evento(TipoEvento.ESTADO, {"mensaje": "Ejecutando la consulta"})
        try:
            resultado = await self._ejecutor.ejecutar(
                sql, dataset, self._limites.filas, self._limites.timeout_ms
            )
        except ErrorEjecucion as e:
            await auditar(EstadoAuditoria.ERROR, sql=sql, motivo=str(e))
            mensaje = f"La consulta falló en la base de datos: {e}"
            await responder(mensaje, sql=sql)
            yield Evento(TipoEvento.ERROR, {"mensaje": mensaje, "sql": sql})
            yield Evento(TipoEvento.FIN)
            return

        await auditar(
            EstadoAuditoria.EJECUTADA,
            sql=sql,
            filas=len(resultado.filas),
            duracion_ms=resultado.duracion_ms,
        )
        yield Evento(TipoEvento.RESULTADO, resultado_a_dict(resultado))

        partes: list[str] = []
        async for fragmento in self._modelo.explicar(pregunta, sql, resultado, historial):
            partes.append(fragmento)
            yield Evento(TipoEvento.TEXTO, {"fragmento": fragmento})
        await responder("".join(partes), sql=sql)

        if propuesta.sugerencias:
            yield Evento(TipoEvento.SUGERENCIAS, {"preguntas": list(propuesta.sugerencias)})
        yield Evento(TipoEvento.FIN)
