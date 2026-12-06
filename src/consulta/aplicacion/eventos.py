"""Events emitted by the `Preguntar` use case while processing a question.

The HTTP adapter turns them into Server-Sent Events; another adapter (CLI, WebSocket) could
consume them the same way without changing the application.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class TipoEvento(StrEnum):
    ESTADO = "estado"  # progress: "leyendo esquema", "generando consulta", …
    DATASET = "dataset"  # dataset chosen for the conversation (only once)
    SQL = "sql"  # validated query about to run
    RESULTADO = "resultado"  # columns, rows and suggested visualization
    TEXTO = "texto"  # explanation chunk (streaming)
    ACLARACION = "aclaracion"  # the agent needs the user to be more specific
    FUERA_DE_ALCANCE = "fuera_de_alcance"
    RECHAZO = "rechazo"  # the query was blocked for security
    ERROR = "error"
    SUGERENCIAS = "sugerencias"  # follow-up questions
    FIN = "fin"


@dataclass(frozen=True)
class Evento:
    tipo: TipoEvento
    datos: dict[str, Any] = field(default_factory=dict)
