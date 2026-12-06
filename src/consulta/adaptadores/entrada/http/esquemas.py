"""HTTP API DTOs (Pydantic). Intentionally kept separate from the domain entities."""

from datetime import datetime

from pydantic import BaseModel, Field

from ....dominio.modelos import Conversacion, Dataset, EntradaAuditoria, Esquema


class CambiarDataset(BaseModel):
    dataset: str = Field(min_length=1, max_length=63)


class CrearConversacion(BaseModel):
    titulo: str | None = Field(default=None, max_length=200)
    dataset: str | None = Field(
        default=None, max_length=63, description="Opcional: si se omite, el agente lo deduce"
    )


class DatasetDTO(BaseModel):
    nombre: str
    descripcion: str | None
    n_tablas: int

    @classmethod
    def desde(cls, d: Dataset) -> "DatasetDTO":
        return cls(nombre=d.nombre, descripcion=d.descripcion, n_tablas=d.n_tablas)


class NuevaPregunta(BaseModel):
    texto: str = Field(min_length=1, max_length=2000)


# DTOs do not include the generated SQL: it is stored in the database (audit log and context for
# follow-up questions) but the API does not expose it.
class MensajeDTO(BaseModel):
    rol: str
    contenido: str
    creado_en: datetime | None


class ConversacionDTO(BaseModel):
    id: int
    titulo: str
    creada_en: datetime
    dataset: str | None
    mensajes: list[MensajeDTO] = []

    @classmethod
    def desde(cls, c: Conversacion) -> "ConversacionDTO":
        return cls(
            id=c.id,
            titulo=c.titulo,
            creada_en=c.creada_en,
            dataset=c.dataset,
            mensajes=[
                MensajeDTO(rol=m.rol.value, contenido=m.contenido, creado_en=m.creado_en)
                for m in c.mensajes
            ],
        )


class ColumnaDTO(BaseModel):
    nombre: str
    tipo: str
    nulable: bool


class ClaveForaneaDTO(BaseModel):
    columnas: list[str]
    tabla_destino: str
    columnas_destino: list[str]


class TablaDTO(BaseModel):
    nombre: str
    descripcion: str | None
    columnas: list[ColumnaDTO]
    claves_foraneas: list[ClaveForaneaDTO]


class EsquemaDTO(BaseModel):
    dataset: str
    tablas: list[TablaDTO]

    @classmethod
    def desde(cls, dataset: str, e: Esquema) -> "EsquemaDTO":
        return cls(
            dataset=dataset,
            tablas=[
                TablaDTO(
                    nombre=t.nombre,
                    descripcion=t.descripcion,
                    columnas=[
                        ColumnaDTO(nombre=c.nombre, tipo=c.tipo, nulable=c.nulable)
                        for c in t.columnas
                    ],
                    claves_foraneas=[
                        ClaveForaneaDTO(
                            columnas=list(fk.columnas),
                            tabla_destino=fk.tabla_destino,
                            columnas_destino=list(fk.columnas_destino),
                        )
                        for fk in t.claves_foraneas
                    ],
                )
                for t in e.tablas
            ],
        )


class AuditoriaDTO(BaseModel):
    pregunta: str
    estado: str
    conversacion_id: int | None
    dataset: str | None
    motivo: str | None
    filas: int | None
    duracion_ms: float | None
    creada_en: datetime | None

    @classmethod
    def desde(cls, a: EntradaAuditoria) -> "AuditoriaDTO":
        return cls(
            pregunta=a.pregunta,
            estado=a.estado.value,
            conversacion_id=a.conversacion_id,
            dataset=a.dataset,
            motivo=a.motivo,
            filas=a.filas,
            duracion_ms=a.duracion_ms,
            creada_en=a.creada_en,
        )
