"""Chooses how to display a result based on its shape. Pure, deterministic rule."""

from .modelos import ResultadoConsulta, Visualizacion

_NUMERICOS = ("int", "numeric", "float", "double", "real", "decimal", "money", "bigint", "smallint")
_TEMPORALES = ("date", "timestamp", "time")


def _es(tipo: str, familia: tuple[str, ...]) -> bool:
    t = tipo.lower()
    return any(f in t for f in familia)


def sugerir_visualizacion(resultado: ResultadoConsulta, max_categorias: int = 30) -> Visualizacion:
    """
    - 1 row x 1 numeric column             → NUMERO
    - 1st column temporal + others numeric → LINEAS
    - 1st column text + others numeric     → BARRAS (unless there are too many categories)
    - any other case                       → TABLA
    """
    tipos = resultado.tipos
    n_filas = len(resultado.filas)
    if n_filas == 0 or not tipos:
        return Visualizacion.TABLA

    if n_filas == 1 and len(tipos) == 1 and _es(tipos[0], _NUMERICOS):
        return Visualizacion.NUMERO

    if len(tipos) >= 2 and all(_es(t, _NUMERICOS) for t in tipos[1:]):
        if _es(tipos[0], _TEMPORALES):
            return Visualizacion.LINEAS
        if not _es(tipos[0], _NUMERICOS) and n_filas <= max_categorias:
            return Visualizacion.BARRAS

    return Visualizacion.TABLA
