"""In-memory adapters: implement the ports without infrastructure (tests and demos)."""

from collections.abc import AsyncIterator, Callable, Sequence
from datetime import UTC, datetime

from ...dominio.errores import DatasetNoEncontrado, ErrorEjecucion
from ...dominio.modelos import (
    Conversacion,
    Dataset,
    EntradaAuditoria,
    Esquema,
    Mensaje,
    PropuestaSQL,
    ResultadoConsulta,
    SeleccionDataset,
)


class ModeloGuionado:
    """Returns predefined choices, proposals and explanations based on the question."""

    def __init__(
        self,
        propuesta: Callable[[str], PropuestaSQL],
        explicacion: str = "Explicación de prueba.",
        eleccion: Callable[[str], SeleccionDataset] | None = None,
    ) -> None:
        self._propuesta = propuesta
        self._explicacion = explicacion
        self._eleccion = eleccion
        self.preguntas: list[str] = []
        self.elecciones: list[str] = []  # questions for which a dataset choice was requested

    async def elegir_dataset(
        self, pregunta: str, datasets: Sequence[Dataset], historial: Sequence[Mensaje]
    ) -> SeleccionDataset:
        self.elecciones.append(pregunta)
        if self._eleccion:
            return self._eleccion(pregunta)
        return SeleccionDataset(dataset=datasets[0].nombre)

    async def proponer_sql(
        self, pregunta: str, esquema: Esquema, historial: Sequence[Mensaje]
    ) -> PropuestaSQL:
        self.preguntas.append(pregunta)
        return self._propuesta(pregunta)

    async def explicar(
        self, pregunta: str, sql: str, resultado: ResultadoConsulta, historial: Sequence[Mensaje]
    ) -> AsyncIterator[str]:
        for palabra in self._explicacion.split(" "):
            yield palabra + " "


class LectorEsquemaFijo:
    """Fixed datasets: {nombre: (descripción, esquema)}."""

    def __init__(self, datasets: dict[str, tuple[str, Esquema]]) -> None:
        self._datasets = datasets

    async def listar_datasets(self) -> list[Dataset]:
        return [
            Dataset(nombre, desc, len(esq.tablas))
            for nombre, (desc, esq) in sorted(self._datasets.items())
        ]

    async def leer(self, dataset: str) -> Esquema:
        if dataset not in self._datasets:
            raise DatasetNoEncontrado(dataset)
        return self._datasets[dataset][1]


class EjecutorFijo:
    """Always returns the same result, or raises `ErrorEjecucion` if an error is given."""

    def __init__(self, resultado: ResultadoConsulta | None = None, error: str | None = None):
        self._resultado = resultado
        self._error = error
        self.ejecutadas: list[str] = []
        self.datasets: list[str] = []  # dataset of each execution

    async def ejecutar(
        self, sql: str, dataset: str, limite_filas: int, timeout_ms: int
    ) -> ResultadoConsulta:
        self.ejecutadas.append(sql)
        self.datasets.append(dataset)
        if self._error or self._resultado is None:
            raise ErrorEjecucion(self._error or "Sin resultado configurado")
        return self._resultado


class RepositorioConversacionesMemoria:
    def __init__(self) -> None:
        self._datos: dict[int, Conversacion] = {}

    async def crear(self, titulo: str, dataset: str | None = None) -> Conversacion:
        # max + 1 (not len + 1): after deleting a conversation, ids are never reused.
        conv = Conversacion(
            id=max(self._datos, default=0) + 1,
            titulo=titulo,
            creada_en=datetime.now(UTC),
            dataset=dataset,
        )
        self._datos[conv.id] = conv
        return conv

    async def fijar_dataset(self, conversacion_id: int, dataset: str) -> None:
        self._datos[conversacion_id].dataset = dataset

    async def obtener(self, conversacion_id: int) -> Conversacion | None:
        return self._datos.get(conversacion_id)

    async def listar(self, limite: int = 50) -> list[Conversacion]:
        return sorted(self._datos.values(), key=lambda c: c.creada_en, reverse=True)[:limite]

    async def agregar_mensaje(self, conversacion_id: int, mensaje: Mensaje) -> None:
        self._datos[conversacion_id].mensajes.append(mensaje)

    async def eliminar(self, conversacion_id: int) -> bool:
        return self._datos.pop(conversacion_id, None) is not None


class AuditoriaMemoria:
    def __init__(self) -> None:
        self.entradas: list[EntradaAuditoria] = []

    async def registrar(self, entrada: EntradaAuditoria) -> None:
        self.entradas.append(entrada)

    async def recientes(self, limite: int = 50) -> list[EntradaAuditoria]:
        return list(reversed(self.entradas))[:limite]
