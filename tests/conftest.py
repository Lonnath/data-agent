"""Fixtures: the application is tested with in-memory adapters (no PostgreSQL or Gemini)."""

import pytest

from consulta.adaptadores.salida.memoria import (
    AuditoriaMemoria,
    EjecutorFijo,
    LectorEsquemaFijo,
    ModeloGuionado,
    RepositorioConversacionesMemoria,
)
from consulta.contenedor import Contenedor
from consulta.dominio.modelos import (
    Columna,
    Esquema,
    PropuestaSQL,
    ResultadoConsulta,
    SeleccionDataset,
    Tabla,
    TipoPropuesta,
)

# Two test datasets: a store (orders) and human resources (employees).
DATASETS = {
    "tienda": (
        "Tienda en línea: pedidos y sus totales",
        Esquema(
            (
                Tabla(
                    "pedido", (Columna("id", "integer", False), Columna("total", "numeric", False))
                ),
            )
        ),
    ),
    "rrhh": (
        "Recursos humanos: empleados y salarios",
        Esquema(
            (
                Tabla(
                    "empleado",
                    (Columna("id", "integer", False), Columna("salario", "numeric", True)),
                ),
            )
        ),
    ),
}

RESULTADO = ResultadoConsulta(
    columnas=("total_pedidos",), tipos=("int8",), filas=((3,),), truncado=False, duracion_ms=2.5
)


def eleccion_por_pregunta(pregunta: str) -> SeleccionDataset:
    """Simulates the dataset inference."""
    p = pregunta.lower()
    if "hola" in p:  # greeting before choosing a topic
        return SeleccionDataset(aclaracion="¡Hola! ¿De qué tema hablamos?", charla=True)
    if "registros" in p:  # question without hints: clarification needed
        return SeleccionDataset(aclaracion="¿De la tienda o de recursos humanos?")
    if "inventado" in p:  # the model answers with a dataset that does not exist
        return SeleccionDataset(dataset="ventas")
    if "empleado" in p or "humanos" in p:
        return SeleccionDataset(dataset="rrhh")
    return SeleccionDataset(dataset="tienda")


def propuesta_por_pregunta(pregunta: str) -> PropuestaSQL:
    """Simulates the model: each test question produces a type of proposal."""
    p = pregunta.lower()
    if "gracias" in p:
        return PropuestaSQL(
            TipoPropuesta.CONVERSACION, mensaje="¡Con gusto!", sugerencias=("¿Y por mes?",)
        )
    if "mejor" in p:
        return PropuestaSQL(TipoPropuesta.ACLARACION, mensaje="¿Mejor según ventas o pedidos?")
    if "clima" in p:
        return PropuestaSQL(TipoPropuesta.FUERA_DE_ALCANCE, mensaje="No tengo datos del clima.")
    if "borra" in p:  # the model gets it wrong and proposes a DELETE: validation must stop it
        return PropuestaSQL(TipoPropuesta.CONSULTA, sql="DELETE FROM pedido")
    if "cruza" in p:  # the model reads a table from another dataset: validation must stop it
        return PropuestaSQL(TipoPropuesta.CONSULTA, sql="SELECT * FROM tienda.pedido")
    if "empleado" in p:
        return PropuestaSQL(TipoPropuesta.CONSULTA, sql="SELECT count(*) AS n FROM empleado")
    return PropuestaSQL(
        TipoPropuesta.CONSULTA,
        sql="SELECT count(*) AS total_pedidos FROM pedido",
        sugerencias=("¿Y por mes?",),
    )


@pytest.fixture
def contenedor() -> Contenedor:
    return Contenedor(
        modelo=ModeloGuionado(
            propuesta_por_pregunta,
            explicacion="Hay 3 pedidos en total.",
            eleccion=eleccion_por_pregunta,
        ),
        lector_esquema=LectorEsquemaFijo(DATASETS),
        ejecutor=EjecutorFijo(RESULTADO),
        conversaciones=RepositorioConversacionesMemoria(),
        auditoria=AuditoriaMemoria(),
    )
