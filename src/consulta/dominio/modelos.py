"""Domain entities and value objects. No external dependencies."""

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

# --- Schema of the analyzed database ------------------------------------------------------


@dataclass(frozen=True)
class Columna:
    nombre: str
    tipo: str
    nulable: bool


@dataclass(frozen=True)
class ClaveForanea:
    columnas: tuple[str, ...]
    tabla_destino: str
    columnas_destino: tuple[str, ...]


@dataclass(frozen=True)
class Tabla:
    nombre: str
    columnas: tuple[Columna, ...]
    claves_foraneas: tuple[ClaveForanea, ...] = ()
    descripcion: str | None = None


@dataclass(frozen=True)
class Dataset:
    """Queryable dataset. In PostgreSQL it is a schema; `nombre` is its name."""

    nombre: str
    descripcion: str | None = None
    n_tablas: int = 0


@dataclass(frozen=True)
class SeleccionDataset:
    """Which dataset the model chose for a question, or the clarification it needs."""

    dataset: str | None = None
    aclaracion: str | None = None
    # True if the message was small talk (a greeting, "gracias"): `aclaracion` is then a
    # conversational answer, not a question about which dataset to use.
    charla: bool = False


@dataclass(frozen=True)
class Esquema:
    tablas: tuple[Tabla, ...]

    def nombres_tablas(self) -> frozenset[str]:
        return frozenset(t.nombre for t in self.tablas)

    def como_texto(self) -> str:
        """Compact representation to give the model as context."""
        lineas: list[str] = []
        for t in self.tablas:
            cols = ", ".join(
                f"{c.nombre} {c.tipo}{'' if c.nulable else ' NOT NULL'}" for c in t.columnas
            )
            lineas.append(f"TABLE {t.nombre} ({cols})")
            if t.descripcion:
                lineas.append(f"  -- {t.descripcion}")
            for fk in t.claves_foraneas:
                lineas.append(
                    f"  FK ({', '.join(fk.columnas)}) -> "
                    f"{fk.tabla_destino}({', '.join(fk.columnas_destino)})"
                )
        return "\n".join(lineas)


# --- Model proposal and result ------------------------------------------------------------


class TipoPropuesta(StrEnum):
    CONSULTA = "consulta"  # the model proposes a SQL query
    ACLARACION = "aclaracion"  # the question is ambiguous: the user must be asked
    FUERA_DE_ALCANCE = "fuera_de_alcance"  # cannot be answered with the schema
    CONVERSACION = "conversacion"  # greeting, thanks or small talk: answered with text


@dataclass(frozen=True)
class PropuestaSQL:
    tipo: TipoPropuesta
    sql: str | None = None
    mensaje: str | None = None  # clarification, out-of-scope reason or small-talk answer
    sugerencias: tuple[str, ...] = ()  # follow-up questions


@dataclass(frozen=True)
class ResultadoConsulta:
    columnas: tuple[str, ...]
    tipos: tuple[str, ...]
    filas: tuple[tuple[Any, ...], ...]
    truncado: bool
    duracion_ms: float


class Visualizacion(StrEnum):
    NUMERO = "numero"
    BARRAS = "barras"
    LINEAS = "lineas"
    TABLA = "tabla"


# --- Conversations and audit log -----------------------------------------------------------


class Rol(StrEnum):
    USUARIO = "usuario"
    ASISTENTE = "asistente"


@dataclass(frozen=True)
class Mensaje:
    rol: Rol
    contenido: str
    sql: str | None = None
    creado_en: datetime | None = None


@dataclass
class Conversacion:
    id: int
    titulo: str
    creada_en: datetime
    dataset: str | None = None  # set on the first question and kept for follow-ups
    mensajes: list[Mensaje] = field(default_factory=list)


class EstadoAuditoria(StrEnum):
    EJECUTADA = "ejecutada"
    RECHAZADA = "rechazada"  # blocked by validation
    ERROR = "error"  # failed in the database
    SIN_SQL = "sin_sql"  # clarification or out of scope


@dataclass(frozen=True)
class EntradaAuditoria:
    pregunta: str
    estado: EstadoAuditoria
    conversacion_id: int | None = None
    dataset: str | None = None
    sql: str | None = None
    motivo: str | None = None
    filas: int | None = None
    duracion_ms: float | None = None
    creada_en: datetime | None = None
