"""Local model (rules, no AI): which SQL it builds for each type of question."""

from datetime import date

import pytest

from consulta.adaptadores.salida.memoria import LectorEsquemaFijo
from consulta.adaptadores.salida.modelo_local import (
    ModeloLocal,
    explicar_resultado,
    planificar,
    raiz,
)
from consulta.dominio.modelos import (
    ClaveForanea,
    Columna,
    Esquema,
    Mensaje,
    ResultadoConsulta,
    Rol,
    Tabla,
    TipoPropuesta,
)
from consulta.dominio.validacion_sql import validar_sql


def _col(nombre: str, tipo: str = "text") -> Columna:
    return Columna(nombre, tipo, True)


EMPLEO = Esquema(
    (
        Tabla("pais", (_col("id", "integer"), _col("nombre"))),
        Tabla(
            "ciudad",
            (_col("id", "integer"), _col("nombre"), _col("pais_id", "integer")),
            (ClaveForanea(("pais_id",), "pais", ("id",)),),
        ),
        Tabla(
            "vacante",
            (
                _col("id", "integer"),
                _col("ciudad_id", "integer"),
                _col("titulo"),
                _col("modalidad"),
                _col("salario_min_usd", "numeric(10,2)"),
                _col("publicada_en", "date"),
            ),
            (ClaveForanea(("ciudad_id",), "ciudad", ("id",)),),
        ),
        Tabla(
            "vacante_habilidad",
            (_col("vacante_id", "integer"), _col("habilidad_id", "integer")),
            (ClaveForanea(("vacante_id",), "vacante", ("id",)),),
        ),
    )
)
MUSICA = Esquema((Tabla("track", (_col("track_id", "integer"), _col("name"))),))


def _sql(pregunta: str) -> str:
    propuesta = planificar(pregunta, EMPLEO)
    assert propuesta.tipo is TipoPropuesta.CONSULTA, propuesta.mensaje
    # Everything the local model generates must pass the same validation as Gemini's SQL.
    validar_sql(propuesta.sql or "", EMPLEO.nombres_tablas(), "empleo")
    return " ".join((propuesta.sql or "").split())


@pytest.mark.parametrize(
    ("palabra", "esperada"),
    [("ciudades", "ciudad"), ("vacantes", "vacante"), ("pais", "pais"), ("categories", "category")],
)
def test_raiz_singulariza(palabra, esperada):
    assert raiz(palabra) == esperada


def test_conteo_usa_la_tabla_completa_y_no_la_parecida():
    assert _sql("¿Cuántas vacantes hay?") == "SELECT count(*) AS total FROM vacante AS t0"


def test_agrupa_por_columna():
    assert "GROUP BY 1" in _sql("vacantes por modalidad")
    assert _sql("vacantes por modalidad").startswith("SELECT t0.modalidad AS modalidad")


def test_agrupa_siguiendo_clave_foranea():
    sql = _sql("¿Qué 5 ciudades tienen más vacantes?")
    assert "JOIN ciudad AS t1 ON t1.id = t0.ciudad_id" in sql
    assert sql.endswith("ORDER BY total DESC LIMIT 5")


def test_agrupa_a_dos_saltos():
    sql = _sql("vacantes por país")
    assert "JOIN pais AS t2 ON t2.id = t1.pais_id" in sql and "t2.nombre AS pais" in sql


def test_serie_temporal():
    sql = _sql("vacantes por mes")
    assert "date_trunc('month', t0.publicada_en)::date AS mes" in sql and "ORDER BY 1" in sql


def test_promedio_por_columna_aunque_no_se_nombre_la_tabla():
    sql = _sql("salario promedio por modalidad")
    assert "round(avg(t0.salario_min_usd)::numeric, 2) AS promedio_salario_min_usd" in sql


def test_listado_con_limite():
    assert _sql("muestra 5 ciudades") == "SELECT * FROM ciudad AS t0 LIMIT 5"


def test_sql_escrito_por_el_usuario_se_usa_tal_cual():
    assert planificar("SELECT 1", EMPLEO).sql == "SELECT 1"
    # A DELETE also goes through: validation is what blocks it (and it gets audited).
    assert planificar("DELETE FROM vacante", EMPLEO).sql == "DELETE FROM vacante"


def test_pedir_modificar_queda_fuera_de_alcance():
    assert planificar("borra las vacantes", EMPLEO).tipo is TipoPropuesta.FUERA_DE_ALCANCE


def test_sin_tabla_reconocible_pide_aclaracion():
    propuesta = planificar("hola", EMPLEO)
    assert propuesta.tipo is TipoPropuesta.ACLARACION and "vacante" in (propuesta.mensaje or "")


def test_sugerencias_son_preguntas_que_el_modelo_sabe_responder():
    for sugerencia in planificar("vacantes por modalidad", EMPLEO).sugerencias:
        assert planificar(sugerencia, EMPLEO).tipo is TipoPropuesta.CONSULTA


@pytest.fixture
def modelo() -> ModeloLocal:
    lector = LectorEsquemaFijo(
        {"empleo": ("Mercado laboral: vacantes", EMPLEO), "chinook": ("Música", MUSICA)}
    )
    return ModeloLocal(lector, pausa=0)


async def test_elige_dataset_por_sus_tablas(modelo):
    datasets = await modelo._lector.listar_datasets()
    assert (await modelo.elegir_dataset("canciones", datasets, [])).dataset == "chinook"
    assert (await modelo.elegir_dataset("vacantes por ciudad", datasets, [])).dataset == "empleo"
    assert (await modelo.elegir_dataset("hola", datasets, [])).dataset is None


async def test_seguimiento_combina_con_la_pregunta_anterior(modelo):
    historial = [Mensaje(Rol.USUARIO, "¿Cuántas vacantes hay?"), Mensaje(Rol.ASISTENTE, "1500")]
    propuesta = await modelo.proponer_sql("¿y por mes?", EMPLEO, historial)
    assert "date_trunc('month'" in (propuesta.sql or "")


async def test_seguimiento_usa_la_tabla_del_sql_anterior(modelo):
    historial = [
        Mensaje(Rol.USUARIO, "¿Cuántas vacantes hay?"),
        Mensaje(Rol.ASISTENTE, "Hay 1500", sql="SELECT count(*) AS total FROM vacante AS t0"),
    ]
    propuesta = await modelo.proponer_sql("¿y por ciudad?", EMPLEO, historial)
    assert "FROM vacante AS t0 JOIN ciudad" in " ".join((propuesta.sql or "").split())


async def test_explicacion_en_fragmentos(modelo):
    r = ResultadoConsulta(("total",), ("int8",), ((1500,),), False, 1.0)
    texto = "".join([f async for f in modelo.explicar("", "", r, [])])
    assert "**1.500**" in texto and "modo local" in texto


def test_explicacion_de_serie_y_de_truncado():
    serie = ResultadoConsulta(
        ("mes", "total"), ("date", "int8"), ((date(2025, 1, 1), 3), (date(2025, 2, 1), 9)), True, 1
    )
    texto = explicar_resultado(serie)
    assert "**9** en 2025-02-01" in texto and "truncado" in texto
