"""Outbound ports: what the application needs from the outside world, expressed as interfaces.

The adapters (PostgreSQL, Gemini, in-memory…) implement these Protocols. The application only
knows these interfaces, so switching providers does not touch the domain or the use cases.
"""

from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from ..dominio.modelos import (
    Conversacion,
    Dataset,
    EntradaAuditoria,
    Esquema,
    Mensaje,
    PropuestaSQL,
    ResultadoConsulta,
    SeleccionDataset,
)


class ModeloLenguaje(Protocol):
    async def elegir_dataset(
        self, pregunta: str, datasets: Sequence[Dataset], historial: Sequence[Mensaje]
    ) -> SeleccionDataset:
        """Infers which dataset the question is about, or asks for clarification."""
        ...

    async def proponer_sql(
        self, pregunta: str, esquema: Esquema, historial: Sequence[Mensaje]
    ) -> PropuestaSQL: ...

    def explicar(
        self,
        pregunta: str,
        sql: str,
        resultado: ResultadoConsulta,
        historial: Sequence[Mensaje],
    ) -> AsyncIterator[str]:
        """Natural-language explanation, emitted in chunks (streaming)."""
        ...


class LectorEsquema(Protocol):
    async def listar_datasets(self) -> list[Dataset]:
        """Datasets the agent can query, with their description."""
        ...

    async def leer(self, dataset: str) -> Esquema:
        """Tables of the dataset. Raises `DatasetNoEncontrado` if it does not exist."""
        ...


class EjecutorConsultas(Protocol):
    async def ejecutar(
        self, sql: str, dataset: str, limite_filas: int, timeout_ms: int
    ) -> ResultadoConsulta:
        """Runs in read-only mode within the given dataset (unqualified table names
        resolve within it). Raises `ErrorEjecucion` if the database rejects it."""
        ...


class RepositorioConversaciones(Protocol):
    async def crear(self, titulo: str, dataset: str | None = None) -> Conversacion: ...

    async def fijar_dataset(self, conversacion_id: int, dataset: str) -> None: ...

    async def obtener(self, conversacion_id: int) -> Conversacion | None: ...

    async def listar(self, limite: int = 50) -> list[Conversacion]: ...

    async def agregar_mensaje(self, conversacion_id: int, mensaje: Mensaje) -> None: ...

    async def eliminar(self, conversacion_id: int) -> bool:
        """Deletes the conversation and its messages. Returns False if it did not exist.
        The audit log is kept (it loses the link to the conversation)."""
        ...


class RegistroAuditoria(Protocol):
    async def registrar(self, entrada: EntradaAuditoria) -> None: ...

    async def recientes(self, limite: int = 50) -> list[EntradaAuditoria]: ...
