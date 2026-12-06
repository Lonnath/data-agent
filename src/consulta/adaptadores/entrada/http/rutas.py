"""FastAPI routes. They only translate HTTP ⇄ use cases; no business logic."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from sse_starlette.sse import EventSourceResponse

from ....aplicacion.eventos import Evento, TipoEvento
from ....contenedor import Contenedor
from ....dominio.errores import ErrorDominio
from .esquemas import (
    AuditoriaDTO,
    CambiarDataset,
    ConversacionDTO,
    CrearConversacion,
    DatasetDTO,
    EsquemaDTO,
    NuevaPregunta,
)

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api")


def contenedor(request: Request) -> Contenedor:
    return request.app.state.contenedor


Dep = Annotated[Contenedor, Depends(contenedor)]


@router.get("/salud")
async def salud(c: Dep) -> dict[str, str]:
    return {"status": "ok", "modelo": c.nombre_modelo}


@router.get("/datasets", response_model=list[DatasetDTO])
async def listar_datasets(c: Dep) -> list[DatasetDTO]:
    return [DatasetDTO.desde(d) for d in await c.explorar_esquema().datasets()]


@router.get("/datasets/{nombre}/esquema", response_model=EsquemaDTO)
async def ver_esquema(nombre: str, c: Dep) -> EsquemaDTO:
    return EsquemaDTO.desde(nombre, await c.explorar_esquema().ejecutar(nombre))


@router.post("/conversaciones", response_model=ConversacionDTO, status_code=201)
async def crear_conversacion(c: Dep, cuerpo: CrearConversacion | None = None) -> ConversacionDTO:
    cuerpo = cuerpo or CrearConversacion()
    conv = await c.gestionar_conversaciones().crear(cuerpo.titulo, cuerpo.dataset)
    return ConversacionDTO.desde(conv)


@router.get("/conversaciones", response_model=list[ConversacionDTO])
async def listar_conversaciones(
    c: Dep, limite: Annotated[int, Query(ge=1, le=200)] = 50
) -> list[ConversacionDTO]:
    return [ConversacionDTO.desde(x) for x in await c.gestionar_conversaciones().listar(limite)]


@router.get("/conversaciones/{conversacion_id}", response_model=ConversacionDTO)
async def ver_conversacion(conversacion_id: int, c: Dep) -> ConversacionDTO:
    return ConversacionDTO.desde(await c.gestionar_conversaciones().obtener(conversacion_id))


@router.patch("/conversaciones/{conversacion_id}", response_model=ConversacionDTO)
async def cambiar_dataset(conversacion_id: int, cuerpo: CambiarDataset, c: Dep) -> ConversacionDTO:
    """Sets or changes the dataset of a conversation (e.g. when the agent could not infer it).
    404 if the conversation or the dataset does not exist."""
    conv = await c.gestionar_conversaciones().cambiar_dataset(conversacion_id, cuerpo.dataset)
    return ConversacionDTO.desde(conv)


@router.delete("/conversaciones/{conversacion_id}", status_code=204)
async def eliminar_conversacion(conversacion_id: int, c: Dep) -> None:
    """204 No Content if deleted; 404 if it does not exist (translated in main.py)."""
    await c.gestionar_conversaciones().eliminar(conversacion_id)


@router.post("/conversaciones/{conversacion_id}/preguntas")
async def preguntar(conversacion_id: int, cuerpo: NuevaPregunta, c: Dep) -> EventSourceResponse:
    """Responds with Server-Sent Events: estado, sql, resultado, texto (streaming), …, fin."""
    await c.gestionar_conversaciones().obtener(conversacion_id)  # 404 before opening the stream

    async def flujo() -> AsyncIterator[dict[str, str]]:
        try:
            async for evento in c.preguntar().ejecutar(conversacion_id, cuerpo.texto):
                if evento.tipo not in _EVENTOS_PRIVADOS:
                    yield _sse(evento)
        except ErrorDominio as e:
            yield _sse(Evento(TipoEvento.ERROR, {"mensaje": str(e)}))
            yield _sse(Evento(TipoEvento.FIN))
        except Exception:
            log.exception("Error inesperado procesando la pregunta")
            yield _sse(Evento(TipoEvento.ERROR, {"mensaje": "Error interno del servidor"}))
            yield _sse(Evento(TipoEvento.FIN))

    return EventSourceResponse(flujo())


@router.get("/auditoria", response_model=list[AuditoriaDTO])
async def ver_auditoria(
    c: Dep, limite: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[AuditoriaDTO]:
    return [AuditoriaDTO.desde(a) for a in await c.consultar_auditoria().ejecutar(limite)]


# The generated SQL NEVER leaves the server: the use case still
# produces, validates, executes and audits it, but this adapter does not expose it.
_EVENTOS_PRIVADOS = {TipoEvento.SQL}
_CAMPOS_PRIVADOS = {"sql"}


def _sse(evento: Evento) -> dict[str, str]:
    datos = {k: v for k, v in evento.datos.items() if k not in _CAMPOS_PRIVADOS}
    return {"event": evento.tipo.value, "data": json.dumps(datos, ensure_ascii=False)}
