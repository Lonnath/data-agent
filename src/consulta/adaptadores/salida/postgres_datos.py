"""Async adapters (asyncpg) over the database being analyzed.

Each dataset is a PostgreSQL schema. They connect with a READ-ONLY user. In addition,
each query runs in a READ ONLY transaction with `statement_timeout`, with `search_path`
restricted to the dataset, and at most `limite_filas + 1` rows are read through a cursor.
"""

import asyncio
import time

import asyncpg

from ...dominio.errores import DatasetNoEncontrado, ErrorEjecucion
from ...dominio.modelos import ClaveForanea, Columna, Dataset, Esquema, ResultadoConsulta, Tabla

# Queryable relations: tables (r), partitioned tables (p), views (v) and materialized
# views (m). Partitions are hidden: the parent table is queried.
_RELACIONES = "c.relkind IN ('r', 'p', 'v', 'm') AND NOT c.relispartition"

# Schemas visible to the connected user, excluding system ones and `public` (empty).
_SQL_DATASETS = f"""
SELECT n.nspname AS nombre,
       obj_description(n.oid, 'pg_namespace') AS descripcion,
       count(c.oid) FILTER (WHERE {_RELACIONES}) AS n_tablas
FROM pg_namespace n
LEFT JOIN pg_class c ON c.relnamespace = n.oid
WHERE n.nspname NOT IN ('public', 'information_schema')
  AND n.nspname NOT LIKE 'pg\\_%'
  AND has_schema_privilege(n.oid, 'USAGE')
GROUP BY n.oid, n.nspname
HAVING count(c.oid) FILTER (WHERE {_RELACIONES}) > 0
ORDER BY n.nspname
"""

_SQL_COLUMNAS = f"""
SELECT c.relname AS tabla, a.attname AS columna,
       format_type(a.atttypid, a.atttypmod) AS tipo, NOT a.attnotnull AS nulable,
       obj_description(c.oid, 'pg_class') AS descripcion
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
WHERE n.nspname = $1 AND {_RELACIONES}
  AND has_table_privilege(c.oid, 'SELECT')
ORDER BY c.relname, a.attnum
"""

_SQL_CLAVES_FORANEAS = """
SELECT cl.relname AS tabla,
       dest.relname AS destino,
       ARRAY(SELECT a.attname FROM unnest(con.conkey) WITH ORDINALITY k(n, o)
             JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = k.n
             ORDER BY k.o) AS columnas,
       ARRAY(SELECT a.attname FROM unnest(con.confkey) WITH ORDINALITY k(n, o)
             JOIN pg_attribute a ON a.attrelid = con.confrelid AND a.attnum = k.n
             ORDER BY k.o) AS columnas_destino
FROM pg_constraint con
JOIN pg_class cl ON cl.oid = con.conrelid
JOIN pg_class dest ON dest.oid = con.confrelid
JOIN pg_namespace ns ON ns.oid = cl.relnamespace
WHERE con.contype = 'f' AND ns.nspname = $1 AND NOT cl.relispartition
  AND con.conparentid = 0
"""


def identificador(nombre: str) -> str:
    """SQL name in double quotes (escapes inner quotes)."""
    return '"' + nombre.replace('"', '""') + '"'


async def crear_pool(dsn: str) -> asyncpg.Pool:
    # min_size=0: the API starts even if the database is not available yet.
    return await asyncpg.create_pool(dsn, min_size=0, max_size=5, command_timeout=30)


class LectorEsquemaPostgres:
    """Lists the datasets and reads tables, columns, foreign keys and comments of each one.
    Caches for `ttl_s` seconds (the catalog and each schema separately)."""

    def __init__(self, pool: asyncpg.Pool, ttl_s: float = 300) -> None:
        self._pool = pool
        self._ttl = ttl_s
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = asyncio.Lock()

    async def _cacheado(self, clave: str, cargar):
        async with self._lock:
            guardado = self._cache.get(clave)
            if guardado and time.monotonic() - guardado[0] < self._ttl:
                return guardado[1]
            try:
                async with self._pool.acquire() as conn:
                    valor = await cargar(conn)
            except (OSError, asyncpg.PostgresError) as e:
                raise ErrorEjecucion(f"No se pudo leer el esquema: {e}") from e
            self._cache[clave] = (time.monotonic(), valor)
            return valor

    async def listar_datasets(self) -> list[Dataset]:
        async def cargar(conn):
            filas = await conn.fetch(_SQL_DATASETS)
            return [Dataset(f["nombre"], f["descripcion"], f["n_tablas"]) for f in filas]

        return await self._cacheado("", cargar)

    async def leer(self, dataset: str) -> Esquema:
        # Only catalog schemas are queried: an arbitrary name never reaches the database.
        if dataset not in {d.nombre for d in await self.listar_datasets()}:
            raise DatasetNoEncontrado(dataset)

        async def cargar(conn):
            columnas = await conn.fetch(_SQL_COLUMNAS, dataset)
            fks = await conn.fetch(_SQL_CLAVES_FORANEAS, dataset)
            return _construir_esquema(columnas, fks)

        return await self._cacheado(f"esquema:{dataset}", cargar)


def _construir_esquema(columnas, fks) -> Esquema:
    por_tabla: dict[str, list[Columna]] = {}
    desc: dict[str, str | None] = {}
    for f in columnas:
        por_tabla.setdefault(f["tabla"], []).append(Columna(f["columna"], f["tipo"], f["nulable"]))
        desc[f["tabla"]] = f["descripcion"]
    fks_por_tabla: dict[str, list[ClaveForanea]] = {}
    for f in fks:
        fks_por_tabla.setdefault(f["tabla"], []).append(
            ClaveForanea(tuple(f["columnas"]), f["destino"], tuple(f["columnas_destino"]))
        )
    return Esquema(
        tuple(
            Tabla(nombre, tuple(cols), tuple(fks_por_tabla.get(nombre, ())), desc.get(nombre))
            for nombre, cols in por_tabla.items()
        )
    )


class EjecutorPostgres:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def ejecutar(
        self, sql: str, dataset: str, limite_filas: int, timeout_ms: int
    ) -> ResultadoConsulta:
        inicio = time.perf_counter()
        try:
            # Double time limit: PostgreSQL's and one on the application side.
            async with asyncio.timeout(timeout_ms / 1000 + 2):
                async with self._pool.acquire() as conn:
                    async with conn.transaction(readonly=True):
                        await conn.execute(f"SET LOCAL statement_timeout = {int(timeout_ms)}")
                        # Unqualified tables resolve within the dataset. set_config with a
                        # parameter (is_local = true) instead of concatenating the name.
                        await conn.execute(
                            "SELECT set_config('search_path', $1, true)", identificador(dataset)
                        )
                        stmt = await conn.prepare(sql)
                        atributos = stmt.get_attributes()
                        cursor = await stmt.cursor()
                        filas = await cursor.fetch(limite_filas + 1)
        except TimeoutError as e:
            raise ErrorEjecucion(f"La consulta superó el tiempo máximo de {timeout_ms} ms") from e
        except asyncpg.QueryCanceledError as e:
            raise ErrorEjecucion(f"La consulta superó el tiempo máximo de {timeout_ms} ms") from e
        except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError) as e:
            raise ErrorEjecucion(str(e)) from e

        truncado = len(filas) > limite_filas
        return ResultadoConsulta(
            columnas=tuple(a.name for a in atributos),
            tipos=tuple(a.type.name for a in atributos),
            filas=tuple(tuple(f.values()) for f in filas[:limite_filas]),
            truncado=truncado,
            duracion_ms=(time.perf_counter() - inicio) * 1000,
        )
