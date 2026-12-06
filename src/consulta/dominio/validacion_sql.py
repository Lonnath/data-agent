"""Read-only SQL validation (application layer).

It is one of several layers: in addition, the database user only has read permissions and each
query runs in a READ ONLY transaction with a maximum duration (see the PostgreSQL adapter).
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from .errores import ConsultaRechazada

# Nodes that can never appear, not even inside a CTE or subquery.
_NODOS_PROHIBIDOS: tuple[type[exp.Expression], ...] = tuple(
    t
    for t in (
        getattr(exp, nombre, None)
        for nombre in (
            "Insert",
            "Update",
            "Delete",
            "Merge",
            "Create",
            "Drop",
            "Alter",
            "AlterTable",
            "TruncateTable",
            "Command",
            "Into",
            "Grant",
            "Copy",
            "Set",
            "Transaction",
            "Commit",
            "Rollback",
            "Use",
        )
    )
    if isinstance(t, type)
)

# PostgreSQL functions with side effects or server access.
FUNCIONES_PROHIBIDAS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "set_config",
        "lo_import",
        "lo_export",
        "lo_unlink",
        "dblink",
        "dblink_exec",
        "pg_advisory_lock",
        "pg_advisory_xact_lock",
        "nextval",
        "setval",
        "txid_current",
        "pg_notify",
        "query_to_xml",
        "pg_execute_server_program",
    }
)


def validar_sql(
    sql: str, tablas_permitidas: frozenset[str] | None = None, esquema: str | None = None
) -> str:
    """Returns the normalized SQL if it is a single read query; otherwise raises
    `ConsultaRechazada` with the reason.

    If `tablas_permitidas` is given, every table in the query must be one of them (or a CTE
    of the query itself) and, if qualified, belong to `esquema`. That way the model cannot
    read another dataset or the system catalogs (pg_catalog, information_schema)."""
    texto = (sql or "").strip()
    if not texto:
        raise ConsultaRechazada("La consulta está vacía")

    try:
        sentencias = [s for s in sqlglot.parse(texto, read="postgres") if s is not None]
    except ParseError as e:
        detalle = e.errors[0]["description"] if e.errors else str(e)
        raise ConsultaRechazada(f"SQL inválido: {detalle}") from e

    if len(sentencias) != 1:
        raise ConsultaRechazada("Solo se permite una sentencia por consulta")

    arbol = sentencias[0]
    if not isinstance(arbol, exp.Query):
        raise ConsultaRechazada("Solo se permiten consultas SELECT o WITH … SELECT")

    for nodo in arbol.walk():
        if isinstance(nodo, _NODOS_PROHIBIDOS):
            raise ConsultaRechazada(
                f"La consulta contiene una operación no permitida: {type(nodo).__name__.upper()}"
            )
        if isinstance(nodo, exp.Func):
            nombre = (nodo.name if isinstance(nodo, exp.Anonymous) else nodo.sql_name()).lower()
            if nombre in FUNCIONES_PROHIBIDAS:
                raise ConsultaRechazada(f"La función {nombre} no está permitida")
        if isinstance(nodo, exp.Lock):  # SELECT … FOR UPDATE
            raise ConsultaRechazada("No se permiten bloqueos (FOR UPDATE / FOR SHARE)")

    if tablas_permitidas is not None:
        _validar_tablas(arbol, tablas_permitidas, esquema)

    return arbol.sql(dialect="postgres")


def _validar_tablas(arbol: exp.Expression, permitidas: frozenset[str], esquema: str | None) -> None:
    ctes = {cte.alias_or_name.lower() for cte in arbol.find_all(exp.CTE)}
    for tabla in arbol.find_all(exp.Table):
        if not isinstance(tabla.this, exp.Identifier):
            continue  # function used as a table, e.g. generate_series(...)
        # PostgreSQL lowercases unquoted names; quoted ones are kept as is.
        nombre = tabla.name if tabla.this.quoted else tabla.name.lower()
        if tabla.catalog:
            raise ConsultaRechazada(f"No se permite consultar otra base de datos ({tabla.catalog})")
        if tabla.db and tabla.db.lower() != (esquema or "").lower():
            raise ConsultaRechazada(
                f"La tabla {tabla.db}.{tabla.name} no pertenece al conjunto de datos actual"
            )
        if not tabla.db and nombre.lower() in ctes:
            continue
        if nombre not in permitidas:
            raise ConsultaRechazada(f"La tabla {tabla.name} no existe en el conjunto de datos")
