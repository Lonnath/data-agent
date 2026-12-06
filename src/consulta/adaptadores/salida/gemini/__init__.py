"""`ModeloLenguaje` port adapter using the Gemini API (async client `client.aio`)."""

from collections.abc import AsyncIterator, Sequence
from functools import cache
from pathlib import Path
from typing import Literal

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, ValidationError

from ....dominio.errores import ModeloNoDisponible
from ....dominio.modelos import (
    Dataset,
    Esquema,
    Mensaje,
    PropuestaSQL,
    ResultadoConsulta,
    Rol,
    SeleccionDataset,
    TipoPropuesta,
)

_PROMPTS = Path(__file__).parent / "prompts"
MAX_FILAS_EN_PROMPT = 50


@cache
def _prompt(nombre: str) -> str:
    return (_PROMPTS / f"{nombre}.md").read_text(encoding="utf-8")


class _PropuestaJSON(BaseModel):
    """Structured output requested from Gemini (`response_schema`)."""

    tipo: Literal["consulta", "aclaracion", "fuera_de_alcance"]
    sql: str | None = Field(default=None, description="Consulta SQL si tipo = consulta")
    mensaje: str | None = Field(
        default=None, description="Pregunta de aclaración o motivo de fuera de alcance"
    )
    sugerencias: list[str] = Field(default_factory=list, max_length=3)


class _EleccionJSON(BaseModel):
    """Structured output for choosing a dataset."""

    dataset: str | None = Field(default=None, description="Nombre del conjunto de datos elegido")
    aclaracion: str | None = Field(
        default=None, description="Pregunta al usuario si no se puede decidir"
    )


def _historial_a_contenidos(historial: Sequence[Mensaje]) -> list[types.Content]:
    contenidos = []
    for m in historial:
        texto = m.contenido if not m.sql else f"{m.contenido}\n[SQL usado: {m.sql}]"
        rol = "user" if m.rol is Rol.USUARIO else "model"
        contenidos.append(types.Content(role=rol, parts=[types.Part.from_text(text=texto)]))
    return contenidos


def _tabla_texto(r: ResultadoConsulta) -> str:
    filas = r.filas[:MAX_FILAS_EN_PROMPT]
    lineas = [" | ".join(r.columnas)]
    lineas += [" | ".join("" if v is None else str(v) for v in f) for f in filas]
    return "\n".join(lineas)


class ModeloGemini:
    def __init__(self, api_key: str | None, modelo: str) -> None:
        self._cliente = genai.Client(api_key=api_key) if api_key else None
        self._modelo = modelo

    def _aio(self):
        if self._cliente is None:
            raise ModeloNoDisponible("Falta GEMINI_API_KEY en las variables de entorno")
        return self._cliente.aio

    async def _estructurado[T: BaseModel](
        self, instrucciones: str, pregunta: str, historial: Sequence[Mensaje], esquema: type[T]
    ) -> T:
        """Calls Gemini asking for JSON shaped like `esquema` (structured output)."""
        aio = self._aio()
        contenidos = _historial_a_contenidos(historial) + [
            types.Content(role="user", parts=[types.Part.from_text(text=pregunta)])
        ]
        config = types.GenerateContentConfig(
            system_instruction=instrucciones,
            response_mime_type="application/json",
            response_schema=esquema,
            temperature=0,
        )
        try:
            respuesta = await aio.models.generate_content(
                model=self._modelo, contents=contenidos, config=config
            )
            if isinstance(respuesta.parsed, esquema):
                return respuesta.parsed
            return esquema.model_validate_json(respuesta.text or "")
        except ValidationError as e:
            raise ModeloNoDisponible(f"Respuesta del modelo con formato inválido: {e}") from e
        except Exception as e:  # network or API errors
            raise ModeloNoDisponible(f"El modelo no respondió: {e}") from e

    async def elegir_dataset(
        self, pregunta: str, datasets: Sequence[Dataset], historial: Sequence[Mensaje]
    ) -> SeleccionDataset:
        lista = "\n".join(f"- {d.nombre}: {d.descripcion or 'sin descripción'}" for d in datasets)
        datos = await self._estructurado(
            _prompt("elegir_dataset").replace("{datasets}", lista),
            pregunta,
            historial,
            _EleccionJSON,
        )
        nombre = (datos.dataset or "").strip().lower()
        if nombre in {d.nombre for d in datasets}:
            return SeleccionDataset(dataset=nombre)
        # Empty name or one made up by the model: treated as "I don't know"; clarification is asked.
        return SeleccionDataset(aclaracion=datos.aclaracion)

    async def proponer_sql(
        self, pregunta: str, esquema: Esquema, historial: Sequence[Mensaje]
    ) -> PropuestaSQL:
        instrucciones = _prompt("proponer_sql").replace("{esquema}", esquema.como_texto())
        datos = await self._estructurado(instrucciones, pregunta, historial, _PropuestaJSON)
        return PropuestaSQL(
            tipo=TipoPropuesta(datos.tipo),
            sql=datos.sql,
            mensaje=datos.mensaje,
            sugerencias=tuple(datos.sugerencias[:3]),
        )

    async def explicar(
        self,
        pregunta: str,
        sql: str,
        resultado: ResultadoConsulta,
        historial: Sequence[Mensaje],
    ) -> AsyncIterator[str]:
        aio = self._aio()
        prompt = (
            _prompt("explicar")
            .replace("{pregunta}", pregunta)
            .replace("{sql}", sql)
            .replace("{n_filas}", str(len(resultado.filas)))
            .replace("{truncado}", ", truncado" if resultado.truncado else "")
            .replace("{tabla}", _tabla_texto(resultado))
        )
        try:
            flujo = await aio.models.generate_content_stream(
                model=self._modelo,
                contents=prompt,
                config=types.GenerateContentConfig(temperature=0.2),
            )
            async for fragmento in flujo:
                if fragmento.text:
                    yield fragmento.text
        except Exception as e:
            raise ModeloNoDisponible(f"El modelo no respondió: {e}") from e
