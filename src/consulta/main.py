"""FastAPI entry point.

Run: uv run uvicorn consulta.main:create_app --factory --reload
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .adaptadores.entrada.http.rutas import router
from .config import Settings
from .contenedor import Contenedor, construir_contenedor
from .dominio.errores import (
    ConversacionNoEncontrada,
    DatasetNoEncontrado,
    ErrorEjecucion,
    ModeloNoDisponible,
)


def create_app(contenedor: Contenedor | None = None, settings: Settings | None = None) -> FastAPI:
    """`contenedor` allows injecting in-memory adapters (tests) without touching the application."""
    settings = settings or (None if contenedor else Settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = contenedor or await construir_contenedor(settings)  # type: ignore[arg-type]
        app.state.contenedor = c
        try:
            yield
        finally:
            await c.cerrar()

    app = FastAPI(
        title="Consulta de datos en lenguaje natural",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origenes if settings else [],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(ConversacionNoEncontrada)
    async def _no_encontrada(_: Request, e: ConversacionNoEncontrada) -> JSONResponse:
        return JSONResponse({"detail": f"No existe la conversación {e}"}, status_code=404)

    @app.exception_handler(DatasetNoEncontrado)
    async def _dataset(_: Request, e: DatasetNoEncontrado) -> JSONResponse:
        return JSONResponse({"detail": f"No existe el conjunto de datos {e}"}, status_code=404)

    @app.exception_handler(ModeloNoDisponible)
    async def _modelo(_: Request, e: ModeloNoDisponible) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.exception_handler(ErrorEjecucion)
    async def _bd(_: Request, e: ErrorEjecucion) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, status_code=503)

    app.include_router(router)
    return app
