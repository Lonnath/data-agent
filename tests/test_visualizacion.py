from consulta.dominio.modelos import ResultadoConsulta, Visualizacion
from consulta.dominio.visualizacion import sugerir_visualizacion


def _r(tipos, filas):
    return ResultadoConsulta(
        columnas=tuple(f"c{i}" for i in range(len(tipos))),
        tipos=tuple(tipos),
        filas=tuple(tuple(f) for f in filas),
        truncado=False,
        duracion_ms=1.0,
    )


def test_numero_unico():
    assert sugerir_visualizacion(_r(["int8"], [[42]])) is Visualizacion.NUMERO


def test_serie_temporal_es_lineas():
    r = _r(["date", "numeric"], [["2024-01-01", 1], ["2024-02-01", 2]])
    assert sugerir_visualizacion(r) is Visualizacion.LINEAS


def test_categorias_con_valores_es_barras():
    r = _r(["text", "int8", "numeric"], [["a", 1, 2.0], ["b", 3, 4.0]])
    assert sugerir_visualizacion(r) is Visualizacion.BARRAS


def test_demasiadas_categorias_es_tabla():
    r = _r(["text", "int8"], [[str(i), i] for i in range(31)])
    assert sugerir_visualizacion(r) is Visualizacion.TABLA


def test_vacio_o_texto_es_tabla():
    assert sugerir_visualizacion(_r(["text"], [])) is Visualizacion.TABLA
    assert sugerir_visualizacion(_r(["text", "text"], [["a", "b"]])) is Visualizacion.TABLA
