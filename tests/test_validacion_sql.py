import pytest

from consulta.dominio.errores import ConsultaRechazada
from consulta.dominio.validacion_sql import validar_sql


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT 1",
        "select nombre, count(*) from cliente group by nombre order by 2 desc limit 10",
        "WITH t AS (SELECT id FROM pedido) SELECT count(*) FROM t",
        "SELECT a.x, b.y FROM a JOIN b ON a.id = b.a_id",
        "SELECT x, rank() OVER (PARTITION BY y ORDER BY z DESC) FROM t",
        "SELECT 1 UNION ALL SELECT 2",
        "SELECT 1;",  # a trailing semicolon is a single statement
    ],
)
def test_acepta_consultas_de_lectura(sql):
    assert validar_sql(sql)


@pytest.mark.parametrize(
    "sql, motivo",
    [
        ("", "vacía"),
        ("DELETE FROM cliente", "SELECT"),
        ("UPDATE cliente SET nombre = 'x'", "SELECT"),
        ("INSERT INTO cliente (id) VALUES (1)", "SELECT"),
        ("DROP TABLE cliente", "SELECT"),
        ("TRUNCATE cliente", "SELECT"),
        ("CREATE TABLE x (id int)", "SELECT"),
        ("GRANT ALL ON cliente TO public", "SELECT"),
        ("SELECT 1; DROP TABLE cliente", "una sentencia"),
        ("SELECT 1; SELECT 2", "una sentencia"),
        ("WITH d AS (DELETE FROM cliente RETURNING *) SELECT * FROM d", "DELETE"),
        ("SELECT * INTO copia FROM cliente", "no permitida"),
        ("SELECT pg_sleep(10)", "pg_sleep"),
        ("SELECT pg_read_file('/etc/passwd')", "pg_read_file"),
        ("SELECT set_config('statement_timeout', '0', false)", "set_config"),
        ("SELECT * FROM cliente FOR UPDATE", "bloqueos"),
        ("SELEC * FORM cliente", None),  # invalid SQL: any reason is fine
    ],
)
def test_rechaza_lo_que_no_es_lectura(sql, motivo):
    with pytest.raises(ConsultaRechazada, match=motivo):
        validar_sql(sql)


# --- Restriction to the conversation's dataset ----------------------------------------------

TABLAS_CHINOOK = frozenset({"album", "artist", "track"})


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT title FROM album",
        "SELECT a.title FROM chinook.album a JOIN artist r ON r.artist_id = a.artist_id",
        "SELECT * FROM ALBUM",  # unquoted, PostgreSQL lowercases it
        "WITH top AS (SELECT * FROM track LIMIT 5) SELECT count(*) FROM top",
        "SELECT g FROM generate_series(1, 3) g",
    ],
)
def test_acepta_tablas_del_dataset(sql):
    assert validar_sql(sql, TABLAS_CHINOOK, "chinook")


@pytest.mark.parametrize(
    "sql, motivo",
    [
        ("SELECT * FROM film", "no existe en el conjunto"),
        ("SELECT * FROM pagila.film", "no pertenece"),
        ("SELECT * FROM album a JOIN pagila.actor x ON true", "no pertenece"),
        ("SELECT * FROM pg_catalog.pg_roles", "no pertenece"),
        ("SELECT * FROM pg_roles", "no existe en el conjunto"),  # pg_catalog is implicit
        ("SELECT * FROM information_schema.tables", "no pertenece"),
        ("SELECT * FROM otra.chinook.album", "otra base"),
        ('SELECT * FROM "ALBUM"', "no existe en el conjunto"),  # quoted names are not normalized
        ("SELECT * FROM album WHERE artist_id IN (SELECT 1 FROM empleo.vacante)", "no pertenece"),
    ],
)
def test_rechaza_tablas_fuera_del_dataset(sql, motivo):
    with pytest.raises(ConsultaRechazada, match=motivo):
        validar_sql(sql, TABLAS_CHINOOK, "chinook")
