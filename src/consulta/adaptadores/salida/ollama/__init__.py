"""`ModeloLenguaje` port adapter with a local LLM served by Ollama.

Ollama runs on the same machine and exposes an HTTP API (http://localhost:11434 by default).
There is no key, quota or cost: the model runs on the local GPU (or CPU).

Endpoint used: POST /api/chat
  - `messages`: instructions (system) + history + question, as in a chat.
  - `format`: a JSON Schema → **structured output**: Ollama constrains generation so the
    response is valid JSON with that shape (the equivalent of Gemini's `response_schema`).
  - `stream`: with True it returns NDJSON (one JSON object per line) as it generates → used
    for the streamed explanation.
"""

import json
import re
from collections.abc import AsyncIterator, Sequence
from functools import cache
from pathlib import Path
from typing import Any, Literal

import httpx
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
MAX_FILAS_EN_PROMPT = 40
# Context window in tokens: the pagila or northwind schema does not fit in the 2048–4096
# default of many models. More context = more GPU memory.
CONTEXTO = 8192


@cache
def _prompt(nombre: str) -> str:
    return (_PROMPTS / f"{nombre}.md").read_text(encoding="utf-8")


# Field order matters: the model generates the JSON in that order, so it first decides
# the type and then writes the rest according to that decision.
class _PropuestaJSON(BaseModel):
    tipo: Literal["consulta", "conversacion", "aclaracion", "fuera_de_alcance"]
    sql: str | None = Field(default=None, description="Consulta SQL si tipo = consulta")
    mensaje: str | None = Field(default=None, description="Respuesta al usuario si no es consulta")
    sugerencias: list[str] = Field(default_factory=list)


class _EleccionJSON(BaseModel):
    charla: bool = Field(default=False, description="True si es un saludo, gracias o charla")
    dataset: str | None = None
    aclaracion: str | None = None


# Short messages that are clearly small talk. Only used as a FALLBACK when the model
# returned neither a dataset nor an answer; the normal decision is made by the model.
_CHARLA = re.compile(
    r"^\W*(hola|buen[oa]s?( d[ií]as| tardes| noches)?|hey|saludos|gracias|muchas gracias|"
    r"genial|perfecto|excelente|ok|okay|vale|listo|chao|ad[ií]os|hasta luego|nos vemos|"
    r"qu[eé] tal|c[oó]mo est[aá]s|qui[eé]n eres|qu[eé] puedes hacer)\b",
    re.IGNORECASE,
)


def _parece_charla(texto: str) -> bool:
    return len(texto) <= 60 and bool(_CHARLA.match(texto.strip()))


def _historial(historial: Sequence[Mensaje]) -> list[dict[str, str]]:
    # The SQL used goes into the history so the model understands follow-ups
    # ("¿y por mes?"). It is internal: the history never goes out to the browser.
    return [
        {
            "role": "user" if m.rol is Rol.USUARIO else "assistant",
            "content": m.contenido if not m.sql else f"{m.contenido}\n[SQL usado: {m.sql}]",
        }
        for m in historial
    ]


def _tabla(r: ResultadoConsulta) -> str:
    lineas = [" | ".join(r.columnas)]
    lineas += [
        " | ".join("" if v is None else str(v) for v in f) for f in r.filas[:MAX_FILAS_EN_PROMPT]
    ]
    return "\n".join(lineas)


class ModeloOllama:
    def __init__(self, url: str, modelo: str, cliente: httpx.AsyncClient | None = None) -> None:
        self._modelo = modelo
        # Generous timeout: the first request loads the model into the GPU (several seconds).
        self._http = cliente or httpx.AsyncClient(
            base_url=url, timeout=httpx.Timeout(180, connect=5)
        )

    async def cerrar(self) -> None:
        await self._http.aclose()

    def _cuerpo(self, mensajes: list[dict[str, str]], **extra: Any) -> dict[str, Any]:
        return {
            "model": self._modelo,
            "messages": mensajes,
            "options": {"temperature": extra.pop("temperatura", 0), "num_ctx": CONTEXTO},
            "keep_alive": "30m",  # keep the model loaded between questions
            **extra,
        }

    async def _estructurado[T: BaseModel](
        self, instrucciones: str, pregunta: str, historial: Sequence[Mensaje], esquema: type[T]
    ) -> T:
        mensajes = [
            {"role": "system", "content": instrucciones},
            *_historial(historial),
            {"role": "user", "content": pregunta},
        ]
        cuerpo = self._cuerpo(mensajes, stream=False, format=esquema.model_json_schema())
        try:
            r = await self._http.post("/api/chat", json=cuerpo)
            r.raise_for_status()
            return esquema.model_validate_json(r.json()["message"]["content"])
        except httpx.ConnectError as e:
            raise ModeloNoDisponible(
                "No hay conexión con Ollama. ¿Está corriendo `ollama serve`?"
            ) from e
        except httpx.HTTPStatusError as e:
            raise ModeloNoDisponible(f"Ollama respondió con error: {e.response.text}") from e
        except (ValidationError, KeyError, ValueError) as e:
            raise ModeloNoDisponible(f"Respuesta del modelo con formato inválido: {e}") from e
        except httpx.HTTPError as e:
            raise ModeloNoDisponible(f"El modelo no respondió: {e!r}") from e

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
        mensaje = (datos.aclaracion or "").strip() or None
        if datos.charla and mensaje:
            return SeleccionDataset(aclaracion=mensaje, charla=True)
        if nombre in {d.nombre for d in datasets}:
            return SeleccionDataset(dataset=nombre)
        if (datos.charla or _parece_charla(pregunta)) and not mensaje:
            # A small model sometimes misses "gracias!" as small talk or leaves it without text:
            # it is asked for a free conversational answer (no JSON), which it does better.
            temas = ", ".join(d.descripcion or d.nombre for d in datasets)
            return SeleccionDataset(
                aclaracion=await self._charlar(pregunta, historial, temas), charla=True
            )
        # Empty or made up: treated as "I don't know" (the UI offers to pick it with buttons).
        return SeleccionDataset(aclaracion=mensaje)

    async def _charlar(self, mensaje: str, historial: Sequence[Mensaje], temas: str) -> str:
        """Small-talk answer in free text (no structured output)."""
        sistema = _prompt("charla").replace("{temas}", temas)
        mensajes = [
            {"role": "system", "content": sistema},
            *_historial(historial),
            {"role": "user", "content": mensaje},
        ]
        try:
            r = await self._http.post(
                "/api/chat", json=self._cuerpo(mensajes, stream=False, temperatura=0.7)
            )
            r.raise_for_status()
            return r.json()["message"]["content"].strip()
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise ModeloNoDisponible(f"El modelo no respondió: {e!r}") from e

    async def proponer_sql(
        self, pregunta: str, esquema: Esquema, historial: Sequence[Mensaje]
    ) -> PropuestaSQL:
        instrucciones = _prompt("proponer_sql").replace("{esquema}", esquema.como_texto())
        datos = await self._estructurado(instrucciones, pregunta, historial, _PropuestaJSON)
        sql = (datos.sql or "").strip().rstrip(";").strip() or None
        tipo = TipoPropuesta(datos.tipo)
        if tipo is TipoPropuesta.CONSULTA and not sql:
            # A small model sometimes says "query" without writing it: better to ask.
            tipo = TipoPropuesta.ACLARACION
        return PropuestaSQL(
            tipo=tipo,
            sql=sql if tipo is TipoPropuesta.CONSULTA else None,
            mensaje=(datos.mensaje or "").strip() or None,
            sugerencias=tuple(s.strip() for s in datos.sugerencias if s.strip())[:3],
        )

    async def explicar(
        self,
        pregunta: str,
        sql: str,
        resultado: ResultadoConsulta,
        historial: Sequence[Mensaje],
    ) -> AsyncIterator[str]:
        # The SQL is NOT passed to the model: that way it cannot leak into the explanation,
        # which does reach the browser. The columns and rows are enough to explain the result.
        datos = (
            f"Pregunta: {pregunta}\n\n"
            f"Resultado ({len(resultado.filas)} filas"
            f"{', truncado' if resultado.truncado else ''}):\n{_tabla(resultado)}"
        )
        mensajes = [
            {"role": "system", "content": _prompt("explicar")},
            {"role": "user", "content": datos},
        ]
        cuerpo = self._cuerpo(mensajes, stream=True, temperatura=0.3)
        try:
            async with self._http.stream("POST", "/api/chat", json=cuerpo) as r:
                r.raise_for_status()
                async for linea in r.aiter_lines():  # NDJSON: one object per line
                    if not linea.strip():
                        continue
                    trozo = json.loads(linea)
                    if fragmento := trozo.get("message", {}).get("content"):
                        yield fragmento
        except httpx.ConnectError as e:
            raise ModeloNoDisponible(
                "No hay conexión con Ollama. ¿Está corriendo `ollama serve`?"
            ) from e
        except httpx.HTTPError as e:
            raise ModeloNoDisponible(f"El modelo no respondió: {e!r}") from e
