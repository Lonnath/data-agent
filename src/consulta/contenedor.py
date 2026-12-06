"""Composition root: the only module that knows both the ports and the concrete adapters."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from .aplicacion.casos_uso import (
    ConsultarAuditoria,
    ExplorarEsquema,
    GestionarConversaciones,
    Limites,
    Preguntar,
)
from .config import Settings
from .puertos import (
    EjecutorConsultas,
    LectorEsquema,
    ModeloLenguaje,
    RegistroAuditoria,
    RepositorioConversaciones,
)


async def _nada() -> None:
    return None


@dataclass
class Contenedor:
    modelo: ModeloLenguaje
    lector_esquema: LectorEsquema
    ejecutor: EjecutorConsultas
    conversaciones: RepositorioConversaciones
    auditoria: RegistroAuditoria
    limites: Limites = field(default_factory=Limites)
    nombre_modelo: str = "simulado"  # shown at /api/salud and in the UI
    cerrar: Callable[[], Awaitable[None]] = _nada

    # --- use cases ---
    def preguntar(self) -> Preguntar:
        return Preguntar(
            self.modelo,
            self.lector_esquema,
            self.ejecutor,
            self.conversaciones,
            self.auditoria,
            self.limites,
        )

    def gestionar_conversaciones(self) -> GestionarConversaciones:
        return GestionarConversaciones(self.conversaciones, self.lector_esquema)

    def explorar_esquema(self) -> ExplorarEsquema:
        return ExplorarEsquema(self.lector_esquema)

    def consultar_auditoria(self) -> ConsultarAuditoria:
        return ConsultarAuditoria(self.auditoria)


async def construir_contenedor(settings: Settings) -> Contenedor:
    """Wires the real adapters: PostgreSQL (asyncpg + async SQLAlchemy) and the model."""
    from .adaptadores.salida.postgres_app import (
        RegistroAuditoriaSQL,
        RepositorioConversacionesSQL,
        crear_motor,
    )
    from .adaptadores.salida.postgres_datos import (
        EjecutorPostgres,
        LectorEsquemaPostgres,
        crear_pool,
    )

    pool_datos = await crear_pool(settings.datos_database_url)
    motor_app = crear_motor(settings.app_database_url)

    cierres: list[Callable[[], Awaitable[None]]] = [pool_datos.close, motor_app.dispose]

    async def cerrar() -> None:
        for c in cierres:
            await c()

    lector = LectorEsquemaPostgres(pool_datos)
    modelo: ModeloLenguaje
    if settings.modelo_lenguaje == "gemini":
        from .adaptadores.salida.gemini import ModeloGemini

        modelo = ModeloGemini(settings.gemini_api_key, settings.gemini_model)
    elif settings.modelo_lenguaje == "ollama":
        from .adaptadores.salida.ollama import ModeloOllama

        ollama = ModeloOllama(settings.ollama_url, settings.ollama_model)
        cierres.append(ollama.cerrar)  # close its HTTP client when the API shuts down
        modelo = ollama
    else:
        from .adaptadores.salida.modelo_local import ModeloLocal

        modelo = ModeloLocal(lector)

    return Contenedor(
        modelo=modelo,
        lector_esquema=lector,
        ejecutor=EjecutorPostgres(pool_datos),
        conversaciones=RepositorioConversacionesSQL(motor_app),
        auditoria=RegistroAuditoriaSQL(motor_app),
        limites=Limites(filas=settings.limite_filas, timeout_ms=settings.timeout_consulta_ms),
        nombre_modelo=settings.modelo_lenguaje,
        cerrar=cerrar,
    )
